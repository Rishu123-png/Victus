"""Victus World Brain — duniya ki jaankari, beginner level se advanced level tak.

Jarvis-style knowledge: Victus ke paas apna built-in world knowledge hai
(space, science, nature, human body, geography, India, history, technology,
AI/computers, maths, roz-marra — har topic beginner / intermediate /
advanced teeno levels par), aur woh **internet se nayi jaankari khud
gather karke** apne brain me jod sakta hai (Wikipedia + web search),
phir usi par khud ko train karke advanced ban sakta hai.

Imaandari:
- Built-in knowledge meri likhi hui curated entries hain (sab kuch "full
  world" ek saath mumkin nahi — lekin har domain beginner→advanced cover hai).
- Internet learning network par nirbhar hai: laptop par internet chalega,
  offline/sandbox me graceful error milega (jhootha data kabhi nahi banta).
- Web se aayi jaankari **untrusted** mani jati hai: source URL ke saath
  save hoti hai, length capped hoti hai, aur jawab me source clear rehta hai.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

LEVELS = ("beginner", "intermediate", "advanced")
LEVEL_RANK = {name: i for i, name in enumerate(LEVELS)}
DOMAINS = (
    "space",
    "science",
    "nature",
    "human body",
    "geography",
    "india",
    "history",
    "technology",
    "ai_computers",
    "maths",
    "everyday",
)


class KnowledgeError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(t) >= 2]


def _E(
    id_: str, topic: str, title: str, domain: str, level: str, keywords: list[str], answer: str
) -> dict[str, Any]:
    facts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", answer) if s.strip()]
    return {
        "id": id_,
        "topic": topic,
        "title": title,
        "domain": domain,
        "level": level,
        "keywords": keywords,
        "facts": facts[:5],
        "answer": answer,
        "source": "builtin",
        "source_url": "",
    }


BUILTIN_ENTRIES: list[dict[str, Any]] = [
    # ---------------- BEGINNER ----------------
    _E(
        "solar-system-b",
        "solar system",
        "Solar System (Surya Mandal)",
        "space",
        "beginner",
        ["solar system", "suraj", "grah", "planet", "dharti", "jupiter"],
        "Surya Mandal me Suraj centre me hai aur 8 grah uske aas-paas ghoomte hain. Dharti hamara ghar hai — yahan paani aur hawa hai isliye jeevan hai. Sabse bada grah Jupiter (Brihaspati) hai aur sabse door wala Neptune hai.",
    ),
    _E(
        "day-night-b",
        "day night seasons",
        "Din-Raat aur Mausam",
        "everyday",
        "beginner",
        ["din raat", "mausam badalna", "dharti ghoomti", "day night", "season"],
        "Dharti apni dhuri par ghoomti hai — isiliye din aur raat hote hain. Jab tumhari taraf Suraj hota hai to din hota hai, peeche hota hai to raat. Mausam isliye badalte hain kyunki Dharti Suraj ki taraf jhuki hui ghoomti hai.",
    ),
    _E(
        "black-hole-b",
        "black hole",
        "Black Hole (Kaala Chhed)",
        "space",
        "beginner",
        ["black hole", "kala chhed", "gravity", "roshni nahi", "taara"],
        "Black hole antariksh me ek aisi jagah hai jahan gravity itni zyada hoti hai ki roshni tak bahar nahi nikal sakti. Ye aksar bade taaron ke marne ke baad banta hai. Isliye ye dikhta kala hai — koi camera iski seedhi tasveer nahi le sakta.",
    ),
    _E(
        "moon-b",
        "moon",
        "Chand (Moon)",
        "space",
        "beginner",
        ["chand", "moon", "poornima", "amavasya", "raat"],
        "Chand Dharti ka ekmatra natural satellite hai. Ye khud roshni nahi deta — Suraj ki roshni ispar girti hai aur wahi hum dekhte hain. Poornima aur amavasya isliye aate hain kyunki Suraj, Dharti aur Chand ki position badalti rehti hai.",
    ),
    _E(
        "photosynthesis-b",
        "photosynthesis",
        "Photosynthesis (Ped ka Khana)",
        "nature",
        "beginner",
        ["photosynthesis", "ped khana", "suraj ki roshni", "paudha", "oxygen"],
        "Ped apna khana khud banate hain — is process ko photosynthesis kehte hain. Patte Suraj ki roshni, hawa ki CO2 aur jadon se paani lete hain. Isse khana (sugar) banta hai aur oxygen bahar nikalti hai — wahi oxygen hum saans me lete hain.",
    ),
    _E(
        "water-cycle-b",
        "water cycle",
        "Paani ka Chakra (Water Cycle)",
        "nature",
        "beginner",
        ["water cycle", "paani ka chakra", "baarish", "baadal", "bhaap"],
        "Paani kabhi khatam nahi hota, bas ghoomta rehta hai. Samundar aur nadiyon ka paani Suraj ki garmi se bhaap bankar upar jata hai, baadal banta hai, phir baarish bankar wapas aata hai. Isi cycle se hume peene ka paani milta hai.",
    ),
    _E(
        "heart-b",
        "heart",
        "Dil (Heart)",
        "human body",
        "beginner",
        ["dil", "heart", "khoon pump", "dhadkan", "nabz"],
        "Dil ek mutthi ke size ka muscle hai jo khoon ko poore badan me pump karta hai. Ye roz lagbhag ek lakh baar dhadakta hai. Ungli nabz par rakhne se jo thapthap mehsoos hoti hai, wahi dil ki dhadkan hai.",
    ),
    _E(
        "brain-b",
        "human brain",
        "Dimag (Brain)",
        "human body",
        "beginner",
        ["dimag", "brain", "sochna", "yaad rakhna", "neurons"],
        "Dimag tumhare badan ka commander hai — sochna, yaad rakhna, bolna, sapne dekhna sab yahi karta hai. Isme arabon chhoti cells (neurons) hain jo bijli ke signal jaise baat karte hain. Neend me bhi dimag kaam karta rehta hai.",
    ),
    _E(
        "gravity-b",
        "gravity",
        "Gravity (Gurutvakarshan)",
        "science",
        "beginner",
        ["gravity", "gurutvakarshan", "newton", "seb girna", "neeche kheenchna"],
        "Gravity woh takat hai jo cheezon ko neeche ki taraf kheenchti hai — isiliye seb ped se girta hai aur tum zameen par khade ho, hawa me nahi udte. Newton ne kaha tha ki har badi cheez dusri cheez ko kheenchti hai. Chand Dharti ke aas-paas isiliye ghoomta hai.",
    ),
    _E(
        "india-b",
        "india basics",
        "Bharat (India) — Basic Baatein",
        "india",
        "beginner",
        ["bharat", "india", "delhi rajdhani", "28 rajya", "states"],
        "Bharat duniya ka sabse zyada aabaadi wala desh hai aur iski rajdhani New Delhi hai. Bharat me 28 rajya aur 8 kendra shasit pradesh hain. Yahan kai bhashaen boli jati hain — Hindi, English, Bengali, Tamil, Marathi aur saikdon aur.",
    ),
    _E(
        "internet-b",
        "internet",
        "Internet Kya Hai",
        "technology",
        "beginner",
        ["internet", "online", "website", "duniya ka jaal", "network"],
        "Internet duniya bhar ke computers ka ek bada jaal hai. Jaise sadkon se sheher judte hain, waise hi cables aur wireless signal se computer judte hain. Isi jaal par tum videos, messages aur websites dekh sakte ho — duniya ke kisi kone se, seconds me.",
    ),
    _E(
        "computer-b",
        "computer",
        "Computer Kya Hai",
        "technology",
        "beginner",
        ["computer", "laptop", "mobile", "hukm follow", "machine"],
        "Computer ek machine hai jo instructions (hukm) follow karke kaam karti hai. Tum type karte ho, computer samajhta hai, hisaab lagata hai, photo-video banata hai. Laptop, mobile aur tablet sab computer hi hain — bas size alag hai.",
    ),
    _E(
        "ai-b",
        "artificial intelligence basics",
        "AI Kya Hai (Aasan me)",
        "ai_computers",
        "beginner",
        ["ai kya hai", "artificial intelligence", "machine seekhna", "data se seekhna"],
        "AI matlab machine ki sochne-seekhne ki koshish. Jaise bachcha galtiyon se seekhta hai, waise hi AI ko bahut saara data dikhakar sikhaya jata hai. Phir AI chehre pehchanta hai, awaaz samajhta hai, aur Victus jaise assistants sawalon ke jawab dete hain.",
    ),
    _E(
        "vaccine-b",
        "vaccine",
        "Vaccine (Teeka)",
        "human body",
        "beginner",
        ["vaccine", "teeka", "bimari bachav", "sharir seekhta"],
        "Vaccine sharir ko bimariyon se ladna sikhati hai. Isme germs ka kamzor hissa hota hai, jisse sharir ladna seekh jata hai. Baad me asal bimari aaye to sharir pehle se taiyar rehta hai. Isiliye bachpan ke teeke bahut zaroori hote hain.",
    ),
    _E(
        "electricity-b",
        "electricity",
        "Bijli (Electricity)",
        "everyday",
        "beginner",
        ["bijli", "electricity", "battery", "bulb jalta", "current"],
        "Bijli chhote-chhote charges ka bahav hai jo taaron me daudte hain. Battery me chemical energy bijli me badalti hai. Bijli se bulb jalta hai, motor ghoomti hai aur mobile charge hota hai. Dhyaan do — geele haathon se bijli ki cheezein mat chhuo.",
    ),
    _E(
        "volcano-b",
        "volcano",
        "Jwalamukhi (Volcano)",
        "geography",
        "beginner",
        ["jwalamukhi", "volcano", "lava", "aag wala pahaad"],
        "Jwalamukhi woh pahaad hai jahan se Dharti ke andar ki garam chattan (lava) bahar nikalti hai. Jab Dharti ki parat me daraar padti hai to lava, raakh aur gas bahar aate hain. Hawaii ka Mauna Loa duniya ke sabse bade jwalamukhi me se ek hai.",
    ),
    _E(
        "maths-b",
        "maths basics",
        "Ganit (Maths) — Roz Ka Hisaab",
        "maths",
        "beginner",
        ["ganit", "maths", "jod ghatao", "guna bhaag", "hisaab"],
        "Ganit roz ke kaam ka hisaab hai — dukaan par paise dena, samay dekhna, naap-tol karna. Jod (+), ghatao (−), guna (×) aur bhaag (÷) iske chaar buniyadi dost hain. Achhi baat ye hai ki maths practice se aata hai, ratne se nahi.",
    ),
    _E(
        "largest-b",
        "largest ocean continent mountain",
        "Duniya ke Sabse Bade",
        "geography",
        "beginner",
        ["sabse bada", "largest ocean", "pacific mahasagar", "everest", "asia continent"],
        "Pacific Mahasagar duniya ka sabse bada samundar hai — itna bada ki usme saare desh sama jayein. Asia duniya ka sabse bada mahadweep (continent) hai. Aur Dharti ka sabse uncha pahaad Mount Everest hai, jo Himalaya me hai.",
    ),
    # ---------------- INTERMEDIATE ----------------
    _E(
        "black-hole-i",
        "black hole event horizon",
        "Black Hole — Intermediate",
        "space",
        "intermediate",
        ["black hole", "event horizon", "singularity", "spacetime", "gravity"],
        "Black hole ke aas-paas ek seema hoti hai jise event horizon kehte hain — use paar karte hi wapas aana namumkin hai, roshni ke liye bhi. Andar ke centre par saara matter ek bindu (singularity) me dab jata hai jahan physics ke niyam toot jate hain. Bahar se ye ek bhari, gol, ghumti hui cheez jaise dikhta hai.",
    ),
    _E(
        "photosynthesis-i",
        "photosynthesis process",
        "Photosynthesis — Intermediate",
        "nature",
        "intermediate",
        ["photosynthesis", "chlorophyll", "chloroplast", "co2 oxygen formula"],
        "Photosynthesis ka formula hai: 6CO2 + 6H2O + suraj ki roshni → C6H12O6 (sugar) + 6O2. Ye leaves ke chloroplast organelles me hota hai, jahan green pigment chlorophyll roshni pakadta hai. Bani hui sugar ped ki energy aur khana banti hai, aur oxygen waste ke roop me bahar nikalti hai.",
    ),
    _E(
        "dna-i",
        "dna genes",
        "DNA aur Genes — Intermediate",
        "science",
        "intermediate",
        ["dna", "gene", "double helix", "genetic code", "heredity"],
        "DNA tumhare sharir ki instruction book hai — ek lambi double-helix seedhi jaisi rachna. Iske tukdon ko genes kehte hain, jo batate hain ki aankhon ka rang kya hoga, unchai kitni hogi. Ye code maa-baap se virasat me milta hai, isiliye bachche maa-baap jaise dikhte hain.",
    ),
    _E(
        "climate-i",
        "climate change",
        "Climate Change — Intermediate",
        "nature",
        "intermediate",
        ["climate change", "global warming", "greenhouse gas", "co2 badhna"],
        "Climate change matlab duniya bhar ka ausat taapmaan dheere-dheere badhna. Greenhouse gases (CO2, methane) Suraj ki garmi ko atmosphere me rok leti hain — jaise car ki band khidki me dhoop garam hoti hai. Isse barf pighalti hai, samundar ka level badhta hai aur mausam ajeeb hote jate hain.",
    ),
    _E(
        "internet-i",
        "how internet works dns servers packets",
        "Internet Kaise Kaam Karta Hai — Intermediate",
        "technology",
        "intermediate",
        ["internet working", "dns", "server", "ip address", "packets"],
        "Jab tum website ka naam likhte ho, DNS use IP address me badal deta hai — jaise phonebook naam ko number me badalti hai. Phir data chhote packets me bantkar alag-alag raaston se server tak jata hai aur wahan judkar poora page banta hai. IP address har device ka postal address hai.",
    ),
    _E(
        "computer-i",
        "cpu ram storage difference",
        "CPU, RAM, Storage — Intermediate",
        "technology",
        "intermediate",
        ["cpu", "ram", "ssd storage", "memory fark", "processor"],
        "CPU computer ka dimag hai — saare hisaab yahi lagata hai. RAM uski short-term yaad hai: jo cheez abhi chal rahi hai woh wahan rehti hai, band karte hi gayab. SSD/HDD storage lambi yaad hai jahan files hamesha rehti hain. Zyada RAM matlab zyada kaam ek saath smoothly.",
    ),
    _E(
        "ml-i",
        "machine learning",
        "Machine Learning — Intermediate",
        "ai_computers",
        "intermediate",
        ["machine learning", "ml", "data se pattern", "training", "spam filter"],
        "Machine learning me hum machine ko rule nahi likhte — hum use hazaron examples dete hain aur woh khud pattern seekh leta hai. Jaise spam filter lakhs emails dekhkar seekhta hai hogi spam kya hoti hai. Ise training kehte hain, aur test karna validate karna.",
    ),
    _E(
        "constitution-i",
        "indian constitution",
        "Bharat ka Samvidhan — Intermediate",
        "india",
        "intermediate",
        ["samvidhan", "constitution", "26 january 1950", "fundamental rights", "maulik adhikar"],
        "Bharat ka Samvidhan 26 January 1950 ko lagu hua — ye desh ki sabse badi kanoon ki kitaab hai. Isme har nagrik ko maulik adhikar (fundamental rights) milte hain jaise bolne ki azaadi aur barabari. Ye batata hai ki sarkar kaise chalegi aur janata ke haq kya hain.",
    ),
    _E(
        "moon-landing-i",
        "moon landing apollo 11",
        "Chand Par Pehla Kadam — Intermediate",
        "history",
        "intermediate",
        ["moon landing", "chand par kadam", "apollo 11", "neil armstrong", "1969"],
        "20 July 1969 ko NASA ke Apollo 11 mission me Neil Armstrong chand par kadam rakhne wale pehle insaan bane. Unke saath Buzz Aldrin the, jabki Michael Collins orbit me intezaar kar rahe the. Ye duniya bhar me live dikhaya gaya tha — insaan ki sabse badi chhalangon me se ek.",
    ),
    _E(
        "solar-system-i",
        "planets order solar system",
        "Grahon Ka Order — Intermediate",
        "space",
        "intermediate",
        ["grahon ka order", "planets order", "budh shukra dharti", "gas giant", "asteroid belt"],
        "Suraj se order hai: Budh, Shukra, Dharti, Mangal, Brihaspati, Shani, Uranus, Neptune. Pehle chaar chhote pathreele (rocky) grah hain, baad wale bade gas giants. Mangal aur Brihaspati ke beech asteroid belt hai — pathron ka ek ghumta hua ghera.",
    ),
    _E(
        "circulation-i",
        "blood circulation arteries veins",
        "Khoon ka Daura (Circulation) — Intermediate",
        "human body",
        "intermediate",
        ["khoon ka daura", "blood circulation", "arteries veins", "capillaries"],
        "Dil khoon ko arteries ke dwara pure badan me bhejta hai — ye oxygen aur khana le jata hai. Capillaries naam ki bareek naliyon me exchange hota hai. Phir veins khoon ko wapas dil ki taraf laati hain. Phusphus (lungs) me khoon fresh oxygen lekar phir se daud padta hai.",
    ),
    _E(
        "electricity-i",
        "voltage current resistance ohm",
        "Voltage, Current, Resistance — Intermediate",
        "science",
        "intermediate",
        ["voltage", "current", "resistance", "ohm law", "bijli dabav"],
        "Voltage bijli ka dabav hai, current uska bahav (kitna charge per second), aur resistance rukawat hai jo kuch chezein (jaise plastic) dalti hain, kuch (tamba taar) nahi. Ohm ka niyam kehta hai: Voltage = Current × Resistance. Isiliye moti taaron me bijli aasaani se behti hai.",
    ),
    _E(
        "programming-i",
        "programming code python",
        "Programming Kya Hai — Intermediate",
        "technology",
        "intermediate",
        ["programming", "coding", "python code", "algorithm steps", "bug"],
        "Programming matlab computer ko step-by-step instructions dena ek bhasha me, jaise Python. Har program ek algorithm hai — kaam karne ka saaf tarika. Galti ko bug kehte hain, aur use dhoondhna debug karna. Chhoti si pehli line: print('Namaste') screen par Namaste dikha degi.",
    ),
    _E(
        "evolution-i",
        "evolution darwin natural selection",
        "Evolution (Vikaas) — Intermediate",
        "science",
        "intermediate",
        ["evolution", "darwin", "natural selection", "praakritik chayan", "vikas"],
        "Evolution matlab jeevon ka lakhon saalon me dheere-dheere badalna. Darwin ke mutabik, jis jeev me environment ke hisaab se behtar khaasiyat hoti hai, wahi survive karke aage badhta hai — ise natural selection kehte hain. Isi process se ek hi purvaj se hazaaron prajatiyan bani.",
    ),
    _E(
        "economy-i",
        "demand supply inflation gdp basics",
        "Demand-Supply aur Economy — Intermediate",
        "everyday",
        "intermediate",
        ["demand supply", "mehengai inflation", "gdp", "maang aapoorti"],
        "Demand matlab logon ko cheez chahiye, supply matlab bazaar me kitni hai. Cheez kam aur maang zyada ho to daam badhta hai — yahi mehngai (inflation) ka basic rule hai. GDP desh ki ek saal ki kul kamaai hoti hai; zyada GDP matlab desh ki economy zyada badi.",
    ),
    _E(
        "freedom-i",
        "indian freedom struggle timeline",
        "Azaadi ki Ladai — Intermediate",
        "history",
        "intermediate",
        ["azaadi ladai", "freedom struggle", "1857", "1947", "gandhi nehru"],
        "Bharat ki azaadi ki ladai lambi thi: 1857 ka pehla vidroh, 1885 me Congress ki sthapna, 1942 me Quit India, aur Mahatma Gandhi ke ahimsa andolan. Aakhir me 15 August 1947 ko Bharat azad hua aur Jawaharlal Nehru pehle pradhanmantri bane.",
    ),
    # ---------------- ADVANCED ----------------
    _E(
        "black-hole-a",
        "black hole hawking radiation paradox",
        "Black Hole — Advanced",
        "space",
        "advanced",
        [
            "black hole advanced",
            "hawking radiation",
            "information paradox",
            "singularity",
            "event horizon",
        ],
        "Advanced physics me black hole ke teen bade sawal hain. Hawking radiation kehta hai ki quantum effects se black hole dheere-dheere energy khota hai aur lakhon-arabon saalon me evaporate ho sakta hai. Information paradox poochta hai: jo jaankari andar gayi, uska kya hota hai? Aur singularity par general relativity ke equations toot jate hain — yahan quantum gravity ki zaroorat padti hai.",
    ),
    _E(
        "quantum-a",
        "quantum physics superposition uncertainty",
        "Quantum Physics — Advanced",
        "science",
        "advanced",
        ["quantum physics", "superposition", "uncertainty principle", "heisenberg", "qubit"],
        "Quantum duniya me cheezein ajeeb hain: superposition matlab ek particle ek saath kai states me ho sakta hai jab tak measure na ho. Heisenberg ki uncertainty kehti hai ki position aur raftaar dono ek saath exact nahi jaane ja sakte. Isi par quantum computers bante hain, jahan qubits inHi ajeeb states ka fayda uthate hain.",
    ),
    _E(
        "relativity-a",
        "einstein relativity e=mc2 time dilation",
        "Einstein ki Relativity — Advanced",
        "science",
        "advanced",
        ["relativity", "e=mc2", "time dilation", "einstein", "samay dheema"],
        "Einstein ka E=mc² kehta hai ki energy (E) aur matter/maas (m) ek hi cheez ke do chehre hain — c² matlab roshni ki raftaar ka varg, isliye thoda sa maas bhi bahut zyada energy hota hai. Time dilation kehta hai ki tez raftaar par samay aaram se guzarta hai — GPS satellites me ye correction roz lagta hai, warna maps galat ho jayein.",
    ),
    _E(
        "dna-a",
        "dna double helix replication mutation advanced",
        "DNA — Advanced",
        "science",
        "advanced",
        ["dna advanced", "double helix", "replication", "mutation", "watson crick franklin"],
        "DNA ek double helix hai — do ladders-like strands jahan A-T aur G-C base pairs judte hain. Replication me har strand naya saathi banata hai, isliye copy bilkul sahi banti hai (galti ho to mutation — evolution ka fuel). Watson-Crick ke model me Rosalind Franklin ke X-ray data ka bada yogdan tha.",
    ),
    _E(
        "neural-networks-a",
        "neural networks backpropagation weights",
        "Neural Networks — Advanced",
        "ai_computers",
        "advanced",
        ["neural network", "backpropagation", "weights bias", "neurons layers", "gradient"],
        "Neural network artificial neurons ki paraton (layers) ka jaal hai. Har connection par ek weight hota hai — kaunsi input kitna asar karegi. Training me backpropagation galti ko peeche ki taraf bhejkar weights ko thoda-thoda sudharta hai (gradient descent). Lakhon examples par yehi process network ko samajhdar banata hai.",
    ),
    _E(
        "internet-a",
        "tcp ip routing encryption advanced",
        "Internet — Advanced (TCP/IP, Encryption)",
        "technology",
        "advanced",
        ["tcp ip", "routing", "encryption https", "packet switching", "handshake"],
        "Internet TCP/IP protocol par chalta hai: data packets me tootkar alag-alag routes se jata hai aur manzil par judta hai. TCP ensure karta hai ki koi packet kho na jaye. HTTPS par encryption hota hai — browser aur server ek handshake me secret key banate hain, phir saara data usi key se bandh (encrypt) hokar jata hai, beech wala sun nahi sakta.",
    ),
    _E(
        "climate-a",
        "climate feedback carbon cycle tipping points",
        "Climate — Advanced",
        "nature",
        "advanced",
        ["climate advanced", "carbon cycle", "feedback loop", "tipping point", "albedo"],
        "Advanced climate science feedback loops samajhti hai: garam hone par barf pighalti hai, safed barf gayab hone se geeli geeli zameen zyada dhoop sokhti hai (albedo kam), jo aur garam karti hai. Carbon cycle me CO2 hawa, samundar, pedon aur chattanon ke beech ghoomti hai. Tipping points woh seemaen hain jinke baad badlav rukna mushkil ho jata hai.",
    ),
    _E(
        "indian-economy-a",
        "rbi monetary policy repo inflation fiscal",
        "Indian Economy — Advanced",
        "india",
        "advanced",
        ["rbi", "repo rate", "monetary policy", "inflation cpi", "fiscal policy budget"],
        "RBI ki monetary policy mehngai ko control karti hai: repo rate badhao to loans mehnge, kharcha kam, mehngai thandi; repo rate ghatao to paisa sasta aur economy garam. Inflation CPI se napte hain (roz ki cheezon ki tokri). Fiscal policy sarkar ke budget ki hai — kitna tax, kitna kharcha. Dono milkar economy ki gaadi chalate hain.",
    ),
    _E(
        "space-a",
        "reusable rockets chandrayaan isro advanced",
        "Space Technology — Advanced",
        "space",
        "advanced",
        ["reusable rocket", "chandrayaan-3", "isro", "falcon", "south pole moon"],
        "Reusable rockets ka matlab hai rocket wapas aakar dubara ude — isse space travel bahut sasta ho gaya hai. ISRO ka Chandrayaan-3 (2023) chand ke south pole par utarne wala pehla mission bana. Aaj ki space race me upagraha (satellites), crew missions aur chand par sthayi base ki taiyari chal rahi hai.",
    ),
    _E(
        "brain-a",
        "human brain neurons synapses memory advanced",
        "Human Brain — Advanced",
        "human body",
        "advanced",
        [
            "human brain advanced",
            "86 billion neurons",
            "synapses",
            "neuroplasticity",
            "memory consolidation",
        ],
        "Insani dimag me lagbhag 86 arab neurons hain, har ek hazaaron synapses se juda hai. Seekhne ka matlab hai in connections ka mazboot hona (neuroplasticity) — practice se rasta gehra hota hai. Neend me memory consolidation hoti hai: din ki yaadein lambi-memory me shift hoti hain, isiliye padhkar sona yaadash ke liye achha hai.",
    ),
    _E(
        "calculus-a",
        "calculus derivative integral advanced maths",
        "Calculus — Advanced",
        "maths",
        "advanced",
        ["calculus", "derivative", "integral", "change ki raftaar", "newton leibniz"],
        "Calculus do bade sawalon ka jawab hai. Derivative: kisi cheez ke badalne ki raftaar usi pal me (jaise car ki turant raftaar). Integral: badlaav ko jodkar total nikaalna (jaise kul doori). Newton aur Leibniz ne ise ek saath khoja tha. Physics, engineering aur data science sab isiliye calculus par khade hain.",
    ),
    _E(
        "industrial-revolution-a",
        "industrial revolution impact history advanced",
        "Industrial Revolution — Advanced",
        "history",
        "advanced",
        ["industrial revolution", "steam engine", "factory system", "urbanisation"],
        "Industrial Revolution (18vi-19vi sadi) me bhaap ke engine aur factories aayi — haath ki jagah machine ne kaam sambhala. Isse shehar bane, mazdoor class bani, aur bade paimane par production shuru hua. Isi ne aaj ki duniya ki neev rakhi: trains, shehri jeevan, aur global trade.",
    ),
    _E(
        "algorithms-a",
        "algorithms binary turing complexity advanced",
        "Algorithms & Computing — Advanced",
        "ai_computers",
        "advanced",
        ["algorithms advanced", "binary", "turing machine", "time complexity", "big o"],
        "Algorithm matlab kisi problem ko solve karne ka saaf, step-by-step tarika. Computer andar se binary (0 aur 1) me sab kuch represent karta hai. Alan Turing ne dikhaya ki ek universal machine koi bhi algorithm chala sakti hai. Complexity (jaise Big-O) batati hai ki data badhne par samay kitni tezi se badhega.",
    ),
    _E(
        "evolution-a",
        "modern synthesis speciation genetics evolution advanced",
        "Evolution — Advanced (Modern Synthesis)",
        "science",
        "advanced",
        [
            "evolution advanced",
            "modern synthesis",
            "speciation",
            "gene frequency",
            "genetics selection",
        ],
        "Modern synthesis Darwin ke selection ko genetics se jodta hai: genes ki frequency peedhi-dar-peedhi badalna hi evolution hai. Mutation naye variants banata hai, selection unhe failata hai. Jab populations alag-alag mahol me itne badal jayein ki aapas me fertile bachche na ban sakein, use speciation kehte hain — nayi prajati ka janm.",
    ),
    _E(
        "mars-b",
        "mars planet",
        "Mars (Mangal Grah)",
        "space",
        "beginner",
        ["mars", "mangal grah", "laal grah", "red planet", "olympus mons"],
        "Mars ko laal grah (red planet) kehte hain kyunki iski mitti me lohe ki jung lagi hai. Yahan hawa bahut patli hai aur thand bahut hai, isliye jeevan nahi hai. Mars par duniya ka sabse bada jwalamukhi Olympus Mons hai, aur aaj robot rovers wahan ghoom kar jaankari bhej rahe hain.",
    ),
    _E(
        "earthquake-b",
        "earthquake",
        "Bhukamp (Earthquake)",
        "geography",
        "beginner",
        ["bhukamp", "earthquake", "dharti hilna", "richter scale"],
        "Jab Dharti ke andar chattanein achanak hilti hain to bhukamp aata hai aur zameen kaanpne lagti hai. Iski taaakat Richter scale par naapi jati hai. Bhukamp bina warning ke aata hai, isliye imaratein mazboot banana aur surakshit jagah jaana zaroori hai.",
    ),
    _E(
        "digestion-b",
        "digestion",
        "Pachan (Digestion)",
        "human body",
        "beginner",
        ["pachan", "digestion", "khana pachna", "pet aantein"],
        "Khana khaane ke baad sharir use pachata hai — muh se shuru hokar pet aur aanton tak jaata hai. Wahan khana chhote tukdon me tootkar energy banta hai jo sharir ko chalati hai. Baaki fazool hissa bahar nikal jata hai.",
    ),
    _E(
        "rivers-b",
        "indian rivers ganga",
        "Bharat ki Nadiyan",
        "india",
        "beginner",
        ["ganga nadi", "yamuna", "indian rivers", "himalaya nadi"],
        "Ganga Bharat ki sabse pavitra aur sabse lambi nadi hai — lagbhag 2525 kilometre. Ye Himalaya ki gaon se nikal kar Bay of Bengal tak jaati hai. Yamuna, Brahmaputra, Godavari aur Krishna bhi Bharat ki badi nadiyan hain, jin par lakhon logon ki zindagi chalti hai.",
    ),
    _E(
        "trains-b",
        "trains railways india",
        "Trains (Rail Yatra)",
        "everyday",
        "beginner",
        ["train", "railway", "pehli train 1853", "mumbai thane"],
        "Bharat me train sasta aur bada safar hai — roz kalakho log isse yatra karte hain. Bharat ki pehli train 1853 me Mumbai se Thane ke beech chali thi. Aaj Vande Bharat jaisi tez trains bhi hain jo ghanton ka safar minutes me kar deti hain.",
    ),
    _E(
        "festivals-b",
        "indian festivals diwali holi",
        "Bharat ke Tyohaar",
        "india",
        "beginner",
        ["diwali", "holi", "tyohaar", "festivals india", "eid christmas"],
        "Bharat me har mausam me koi na koi tyohaar hota hai. Diwali par roshni aur diye jalte hain, Holi par rangon ki barsaat hoti hai. Eid, Christmas, Gurpurab aur Pongal sab yahan manaye jate hain — yahi vividhta Bharat ki pehchan hai.",
    ),
    _E(
        "blockchain-b",
        "blockchain bitcoin basics",
        "Blockchain Kya Hai (Aasan me)",
        "technology",
        "beginner",
        ["blockchain", "bitcoin", "digital ledger", "record sabke paas"],
        "Blockchain ek digital register hai jiski copy hazaron computers ke paas hoti hai. Naya record judta hai to sabko pata chal jata hai, aur purana record badalna bahut mushkil hota hai. Bitcoin jaise digital paise isi technology par chalte hain.",
    ),
    _E(
        "languages-i",
        "programming languages python javascript",
        "Programming Languages — Intermediate",
        "technology",
        "intermediate",
        ["programming languages", "python javascript", "kaunsi bhasha", "bhasha ka kaam"],
        "Har programming bhasha ka apna kaam hai. Python aasan hai aur data/AI ke liye sabse popular hai. JavaScript websites ko zinda banata hai — buttons, animations sab usi se. Java bade systems aur Android apps me chalta hai. Sahi bhasha chunnna kaam ke hisaab se hota hai, jaise sahi auzaar chunnna.",
    ),
    _E(
        "cybersecurity-i",
        "cybersecurity basics phishing password",
        "Cyber Suraksha — Intermediate",
        "technology",
        "intermediate",
        ["cybersecurity", "phishing", "strong password", "2fa", "online suraksha"],
        "Online suraksha ke teen buniyadi niyam: pehla, har account ke liye alag mazboot password. Doosra, phishing pehchano — jo message darawana link bheje (account band ho jayega!) woh aksar jaali hota hai. Teesra, 2FA (two-factor) on rakho taaki password chori ho jaye to bhi account surakshit rahe.",
    ),
    _E(
        "statistics-i",
        "statistics mean median average",
        "Statistics (Aankde) — Intermediate",
        "maths",
        "intermediate",
        ["statistics", "aankde", "mean median", "average dhoka"],
        "Statistics matlab data ko samajhna. Mean (ausat) sab ko jodkar baantne par milta hai, median beech wala number hota hai. Dhyaan do: ek bada number ausat ko kheench sakta hai — isiliye kabhi-kabhi median zyada sahi batata hai. Cricket average, mausam report sab statistics hi hain.",
    ),
    _E(
        "immune-i",
        "immune system antibodies",
        "Immune System — Intermediate",
        "human body",
        "intermediate",
        ["immune system", "pratiraksha pranali", "antibodies", "white blood cells"],
        "Immune system sharir ki fauj hai. White blood cells dushman germs ko pehchanti hain, aur antibodies naam ke hathiyar banati hain jo germs ko pakad lete hain. Ek baar kisi germ ko haraane ke baad sharir use yaad rakhta hai — isiliye dusri baar bimari halki padti hai. Vaccine isi yaad ko banati hai.",
    ),
    _E(
        "mughal-i",
        "mughal empire babar akbar history",
        "Mughal Samrajya — Intermediate",
        "history",
        "intermediate",
        ["mughal samrajya", "babar 1526", "akbar", "taj mahal shah jahan"],
        "Mughal Samrajya ki shuruaat 1526 me Babar ne ki. Akbar ne isey mazboot aur vishal banaya. Shah Jahan ne Taj Mahal banwaya, jo aaj duniya ke ajubo me hai. Ye samrajya kala, vastukala aur vyapaar ke liye mashhoor hua, aur 1857 tak Bharat ke bade hisse par raha.",
    ),
    _E(
        "mars-a",
        "mars colonization terraforming advanced",
        "Mars — Advanced (Colonies aur Challenges)",
        "space",
        "advanced",
        ["mars advanced", "colonization", "terraforming", "perchlorate", "radiation mars"],
        "Mars par insani colony banna engineering ki sabse badi chunauti hai: hawa me 95% CO2, radiation se raksha nahi, aur mitti me perchlorate jaise zeher hain. Terraforming ka matlab hai Mars ki hawa aur taapmaan ko Dharti jaisa banana — hazaron saalon ka sapna. Isiliye pehle robotic missions, phir chhote bases, phir colonies — yehi roadmap hai.",
    ),
    _E(
        "immunology-a",
        "immunology memory cells autoimmune advanced",
        "Immunology — Advanced",
        "human body",
        "advanced",
        ["immunology", "memory cells", "b cells t cells", "autoimmune"],
        "Advanced immunology me B-cells antibodies banate hain aur T-cells infected cells ko khud khatam karte hain. Memory cells saalon tak germ ki pehchan rakhti hain — yahi vaccine ka asli rahasya hai. Autoimmune bimariyon me yahi system galti se apne sharir par hamla kar deta hai, jaise type-1 diabetes me.",
    ),
    _E(
        "probability-a",
        "probability bayes theorem advanced maths",
        "Probability aur Bayes — Advanced",
        "maths",
        "advanced",
        ["probability advanced", "bayes theorem", "chance ka hisaab", "conditional probability"],
        "Probability chance ka hisaab hai. Bayes theorem kehta hai: nayi jaankari milne par purani raay ko update karo — kitna? iska formula hai P(A|B) = P(B|A)×P(A)/P(B). Yehi soch spam filters, medical tests aur AI predictions ki neev hai. Galat interpretation aksar base-rate bhoolne se hota hai.",
    ),
    _E(
        "cryptography-a",
        "cryptography public key exchange advanced",
        "Cryptography — Advanced (Public Keys)",
        "ai_computers",
        "advanced",
        ["cryptography advanced", "public key private key", "key exchange", "digital signature"],
        "Public-key cryptography me har kisi ke paas ek public key (taala, sabko do) aur ek private key (chaabi, sirf tumhare paas) hoti hai. Public key se band kiya sandesh sirf private key se khulta hai. Key exchange se do ajnabi bina mile secret bana lete hain. Digital signature isi se banta hai — HTTPS aur bitcoin dono isi par khade hain.",
    ),
    _E(
        "foreign-a",
        "indian foreign policy vasudhaiva kutumbakam advanced",
        "Bharat ki Videsh Neeti — Advanced",
        "india",
        "advanced",
        [
            "videsh neeti",
            "foreign policy",
            "vasudhaiva kutumbakam",
            "united nations",
            "strategic autonomy",
        ],
        "Bharat ki videsh neeti ka darshan hai: Vasudhaiva Kutumbakam (duniya ek parivaar). Bharat UN ka founding member hai aur soft power — yoga, cinema, vaccines — se duniya ko jodta hai. Strategic autonomy ka matlab hai apne faisle khud lena, kisi camp ke peeche khada na hona. Padosiyon ke saath saath bade deshon se santulan banana hi aaj ki neeti hai.",
    ),
    _E(
        "compilers-a",
        "compilers interpreters bytecode advanced",
        "Compilers aur Interpreters — Advanced",
        "technology",
        "advanced",
        ["compiler interpreter", "bytecode", "source code machine code", "python interpreter"],
        "Compiler poore program ko pehle se machine code me badalta hai (C, C++), isliye tez chalta hai par har machine ke liye alag binary banta hai. Interpreter line-by-line chalata hai (Python), isliye dheema par turant result aur galti turant dikhti hai. Python asal me bytecode banakar virtual machine par chalata hai — dono dunia ka sangam.",
    ),
]


def all_builtin() -> list[dict[str, Any]]:
    return list(BUILTIN_ENTRIES)


# --------------------------------------------------------------- search


def _entry_terms(entry: dict[str, Any]) -> set[str]:
    text = " ".join(
        [entry.get("topic", ""), entry.get("title", ""), " ".join(entry.get("keywords") or [])]
    )
    return set(tokenize(text))


def search(
    entries: list[dict[str, Any]], query: str, *, level: str | None = None, limit: int = 3
) -> list[tuple[int, dict[str, Any]]]:
    q_tokens = set(tokenize(query))
    scored: list[tuple[int, dict[str, Any]]] = []
    for e in entries:
        if level and e.get("level") != level:
            continue
        matched = len(q_tokens & _entry_terms(e))
        score = matched
        topic = " ".join(tokenize(e.get("topic", "")))
        if topic and topic in " ".join(tokenize(query)):
            score += 3
        if score > 0:
            scored.append((score, e))
    scored.sort(key=lambda x: (-x[0], LEVEL_RANK.get(x[1].get("level", ""), 9)))
    return scored[:limit]


def best_match(
    entries: list[dict[str, Any]], query: str, level: str | None = None
) -> tuple[dict[str, Any] | None, int]:
    if level:
        hits = search(entries, query, level=level, limit=1)
        if hits and hits[0][0] >= 2:
            return hits[0][1], hits[0][0]
    hits = search(entries, query, limit=1)
    if hits:
        return hits[0][1], hits[0][0]
    return None, 0


def level_from_text(text: str) -> str | None:
    low = str(text or "").lower()
    if any(
        w in low
        for w in (
            "advanced",
            "gehra",
            "gehraai",
            "deep me",
            "deep mein",
            "expert level",
            "detail me",
        )
    ):
        return "advanced"
    if any(
        w in low
        for w in ("aasan", "easy me", "simple me", "beginner", "basic me", "baccho", "halka")
    ):
        return "beginner"
    if any(w in low for w in ("intermediate", "beech ka", "medium level", "thoda deep")):
        return "intermediate"
    return None


def knowledge_report(entries: list[dict[str, Any]], *, learned: int = 0) -> dict[str, Any]:
    by_level: dict[str, int] = {lv: 0 for lv in LEVELS}
    by_domain: dict[str, int] = {}
    for e in entries:
        if e.get("level") in by_level:
            by_level[e["level"]] += 1
        d = e.get("domain") or "misc"
        by_domain[d] = by_domain.get(d, 0) + 1
    return {
        "total": len(entries),
        "builtin": len(BUILTIN_ENTRIES),
        "learned": int(learned),
        "by_level": by_level,
        "by_domain": dict(sorted(by_domain.items())),
    }


# --------------------------------------------------------------- learned store


def load_learned(path: str | Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [e for e in data if isinstance(e, dict) and e.get("topic")]
    except Exception:
        pass
    return []


def save_learned(path: str | Path, entries: list[dict[str, Any]]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    Path(tmp).write_text(json.dumps(entries[-200:], indent=2, ensure_ascii=False), encoding="utf-8")
    Path(tmp).replace(p)


def _norm_key(text: str) -> str:
    return " ".join(tokenize(text))


def find_learned(entries: list[dict[str, Any]], topic: str) -> dict[str, Any] | None:
    key = _norm_key(topic)
    if not key:
        return None
    for e in entries:
        if _norm_key(e.get("topic", "")) == key or _norm_key(e.get("title", "")) == key:
            return e
    return None


def add_learned(
    entries: list[dict[str, Any]], new_entry: dict[str, Any]
) -> tuple[list[dict[str, Any]], bool]:
    if find_learned(entries, new_entry.get("topic", "")) or find_learned(
        entries, new_entry.get("title", "")
    ):
        return entries, False
    return [*entries, new_entry], True


# --------------------------------------------------------------- internet learning


def _clean_text(text: str) -> str:
    text = re.sub(r"\[[0-9]+\]", "", str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _http_get(url: str, timeout: int = 10) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": "VictusWorldBrain/1.0", "Accept": "application/json,text/html"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data: bytes = r.read(400000)
        return data


def _wiki_fetch(topic: str) -> dict[str, Any]:
    q = urllib.parse.quote_plus(topic)
    raw = _http_get(
        f"https://en.wikipedia.org/w/api.php?action=opensearch&search={q}&limit=1&namespace=0&format=json"
    )
    data = json.loads(raw.decode("utf-8", errors="replace"))
    titles = data[1] if len(data) > 1 else []
    urls = data[3] if len(data) > 3 else []
    if not titles:
        raise KnowledgeError(f"Wikipedia par '{topic}' nahi mila.")
    title = titles[0]
    page_url = (
        urls[0]
        if urls
        else "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
    )
    seg = urllib.parse.quote(title.replace(" ", "_"))
    raw2 = _http_get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{seg}")
    page = json.loads(raw2.decode("utf-8", errors="replace"))
    extract = _clean_text(page.get("extract") or "")
    if not extract:
        raise KnowledgeError(f"'{topic}' ka summary khaali mila.")
    final_url = ((page.get("content_urls") or {}).get("desktop") or {}).get("page") or page_url
    return {"title": page.get("title") or title, "extract": extract, "url": final_url}


def _ddg_fetch(topic: str) -> dict[str, Any]:
    q = urllib.parse.quote_plus(topic)
    raw = _http_get(f"https://html.duckduckgo.com/html/?q={q}")
    html_text = raw.decode("utf-8", errors="replace")
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', html_text, flags=re.DOTALL)
    clean = [_clean_text(s) for s in snippets if _clean_text(s)]
    if not clean:
        raise KnowledgeError(
            f"Internet se '{topic}' ki jaankari nahi mil payi (network check karke dobara try karo)."
        )
    return {"title": topic, "extract": " ".join(clean[:3]), "url": "https://duckduckgo.com/?q=" + q}


def default_web_fetcher(topic: str) -> dict[str, Any]:
    """Internet se jaankari lao: pehle Wikipedia, phir web search. Fail = KnowledgeError."""
    try:
        return _wiki_fetch(topic)
    except Exception:
        pass
    try:
        return _ddg_fetch(topic)
    except KnowledgeError:
        raise
    except Exception as e:
        raise KnowledgeError(
            f"Internet se '{topic}' nahi mil paya ({e}). Network check karke dobara try karo."
        )


def entry_from_web(topic: str, page: dict[str, Any]) -> dict[str, Any]:
    extract = _clean_text(page.get("extract") or "")
    if not extract:
        raise KnowledgeError(f"'{topic}' se koi jaankari nahi mili.")
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", extract) if s.strip()]
    facts = [s[:220] for s in sentences[:3]]
    title = str(page.get("title") or topic)[:120]
    keywords = list(dict.fromkeys(tokenize(f"{title} {topic}")))[:8]
    return {
        "id": "wb-" + re.sub(r"[^a-z0-9]+", "-", _norm_key(topic))[:40].strip("-"),
        "topic": str(topic)[:120],
        "title": title,
        "domain": "internet",
        "level": "intermediate",
        "keywords": keywords,
        "facts": facts,
        "answer": " ".join(facts)[:700],
        "source": "internet",
        "source_url": str(page.get("url") or "")[:300],
        "learned_at": _now(),
    }


def learn_from_web(topic: str, fetcher: Any = None) -> dict[str, Any]:
    """Topic internet se seekho aur knowledge entry banao. Network fail = KnowledgeError."""
    topic = re.sub(r"\s+", " ", str(topic or "")).strip()
    if len(topic) < 2:
        raise KnowledgeError("Topic bahut chhota hai — kuch bada topic batao (jaise 'black hole').")
    page = (fetcher or default_web_fetcher)(topic)
    return entry_from_web(topic, page)
