# Hybrid Model Routing (Phase 4)

Victus ka brain **local-first** hai aur model **kabhi zaroori nahi**: koi
route healthy na ho to rule-planner + local brain (purani guaranteed path)
chalti hai. Router sirf ye decide karta hai ki agar model use ho to
*kaunsa* — har output phir bhi gateway schema-validation aur kernel policy
se guzarta hai (ADR-0001: intelligence propose karti hai, kernel permit
karta hai).

## Routes kahan se aate hain

1. **Primary route** — effective brain config (env > `data/brain_config.json`
   > `config/models.toml [planner]`). Provider `groq` ya public host =
   cloud; loopback/LAN host = local.
2. **Catalogue routes** — `config/models.toml` ke enabled `[[model]]`
   entries. Local models Ollama endpoint par hi milte hain; cloud entries
   ko `api_key_env` chahiye hota hai. `use_for` se purposes bante hain
   (`planning`/`coding` → planner, `routing`/`chat` → chat).

## Routing policy

| Task | Route |
| --- | --- |
| Simple commands | Deterministic local logic (rule planner) |
| Memory retrieval | Local |
| Basic conversation | Local model pehle |
| Complex analysis (lambi instruction) | Cloud pehle (`prefer=auto`) |
| **Sensitive personal context** (profile/memory prompt me) | **Local-only**, jab tak `allow_cloud` explicit na ho |
| No internet / route down | Dusra healthy route, warna rule fallback |

`prefer` (`auto`|`local`|`cloud`) config is heuristic ko override karta hai.
Privacy gate `prefer` se upar hai: sensitive + `allow_cloud=false` = cloud
candidates pool se bahar, chahe `prefer=cloud` ho.

## Config

Runtime (`victus` dashboard Brain settings se ya seedha
`data/brain_config.json`), `routing` key — keys sirf env se aate hain,
kabhi file me save nahi hote:

```json
{
  "routing": {
    "allow_cloud": false,
    "prefer": "auto",
    "vram_budget_mb": 4096
  }
}
```

Env equivalents (env jeet-ta hai): `VICTUS_ROUTER_ALLOW_CLOUD=1`,
`VICTUS_ROUTER_PREFER=local|cloud|auto`,
`VICTUS_ROUTER_VRAM_BUDGET_MB=4096`.

Commands:

```powershell
victus models status     # routes + health probe + policy + stats
```

API: `GET /brain` me `routes`/`routes_line`/`routing`/`route_stats`;
`GET /models/status` me fresh probes ke saath poora snapshot.

Stats (decisions/fallbacks/choices) abhi process-local counters hain —
persistent usage ledger roadmap ka baad ka item hai.

## RTX 3050 (4GB VRAM) — laptop par benchmark steps

Audit note: default `qwen3:8b` Q4 (~4.7GB weights) 4GB VRAM se bada hai,
isliye poora GPU par nahi rahega (CPU spill = slow). Ye steps laptop par
chalao, phir sabse fit model default banao:

1. `ollama pull qwen3:3b` aur `ollama pull llama3.2:3b` (dono ~2GB class,
   4GB VRAM me comfortable).
2. Har model ke liye: Brain settings me model set karo →
   `victus models status` (size_mb + VRAM-RISK flag dikhega).
3. `ollama ps` se dekho model poora GPU par load hua ya spill ho raha hai.
4. Ek plan chalao (`victus plan` ya dashboard chat) aur time note karo;
   planner ko structured JSON abhi bhi sahi mil raha hai ya nahi dekho.
5. Jo model tez + sahi JSON de, wahi `model` me rakho; bada model sirf
   occasional complex kaam ke liye catalogue me `enabled` rakho.

`vram_budget_mb` apni GPU se match karo taaki `victus models status`
VRAM-RISK sahi flag kare.
