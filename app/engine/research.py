"""Pesquisa e desenvolvimento: libera categorias (Básico, Executivo, Esportivo) e peças.

Um modelo só pode ser produzido quando a peça dele E a categoria dele estão pesquisadas.
Um conjunto montado (ex.: motor completo) exige antes a pesquisa de todas as peças que o compõem.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import catalog as C
from ..models import Research, Save
from .common import GameError, day_of_month, event, fmt_money, ledger, require_cash


def items(niche: str) -> list[dict]:
    """Tudo que pode ser pesquisado no nicho, com custo, prazo e pré-requisitos."""
    out = []
    for cat, r in C.CATEGORY_RESEARCH.items():
        out.append({"key": f"cat:{cat}", "kind": "categoria", "name": C.CATEGORY_LABEL[cat],
                    "cost": r["cost"], "days": r["days"], "requires": list(r["requires"])})
    for pk in C.NICHES[niche]["parts"]:
        p = C.PARTS[pk]
        if p.is_assembly:
            cost = C.ASSEMBLY_RESEARCH_BASE + C.ASSEMBLY_RESEARCH_PER_COMPONENT * len(p.components)
            days = C.ASSEMBLY_RESEARCH_DAYS
            req = [f"part:{c}" for c in p.components]
        else:
            cost = C.PART_RESEARCH_BASE + C.PART_RESEARCH_PER_WORK * p.work
            days = 2 + int(p.work) // 2
            req = []
        out.append({"key": f"part:{pk}", "kind": "conjunto" if p.is_assembly else "peca", "name": p.name,
                    "cost": cost, "days": days, "requires": req, "machine": p.machine})
    return out


def _item(niche: str, key: str) -> dict:
    for it in items(niche):
        if it["key"] == key:
            return it
    raise GameError("Pesquisa inválida para o seu nicho.")


def rows(db: Session, save: Save) -> dict[str, Research]:
    return {r.key: r for r in db.scalars(select(Research).where(Research.save_id == save.id))}


def unlocked(db: Session, save: Save) -> set[str]:
    if not save.research_v:  # saves anteriores à pesquisa: tudo liberado
        return {it["key"] for it in items(save.niche)}
    return {k for k, r in rows(db, save).items() if r.done}


def model_lock(done: set[str], model: C.ProductModel) -> str | None:
    """Motivo do bloqueio do modelo, ou None se ele pode ser produzido."""
    missing = []
    if f"part:{model.part}" not in done:
        missing.append(C.PARTS[model.part].name)
    if f"cat:{model.category}" not in done:
        missing.append(f"categoria {C.CATEGORY_LABEL[model.category]}")
    return ("Pesquise " + " e ".join(missing) + " em Fábrica › Pesquisa.") if missing else None


def start(db: Session, save: Save, key: str) -> dict:
    it = _item(save.niche, key)
    have = rows(db, save)
    if key in have:
        raise GameError("Esta pesquisa já foi feita." if have[key].done else "Esta pesquisa já está em andamento.")
    done = unlocked(db, save)
    missing = [k for k in it["requires"] if k not in done]
    if missing:
        names = {i["key"]: i["name"] for i in items(save.niche)}
        raise GameError("Antes pesquise: " + ", ".join(names[k] for k in missing) + ".")
    require_cash(save, it["cost"])
    ledger(db, save, "pesquisa", -it["cost"], f"Pesquisa: {it['name']}")
    db.add(Research(save_id=save.id, key=key, cost=it["cost"], day_started=save.day, day_done=save.day + it["days"]))
    db.flush()
    return {"message": f"Pesquisa de {it['name']} iniciada ({fmt_money(it['cost'])}). "
                       f"Fica pronta em {it['days']} dia(s), no dia {day_of_month(save.day + it['days'])}."}


def process(db: Session, save: Save) -> None:
    names = {i["key"]: i["name"] for i in items(save.niche)}
    for r in rows(db, save).values():
        if not r.done and r.day_done <= save.day:
            r.done = True
            event(db, save, "sucesso", f"Pesquisa concluída: {names.get(r.key, r.key)}. Já pode produzir!")


def overview(db: Session, save: Save, day_progress: float = 0.0) -> dict:
    have = rows(db, save)
    done = unlocked(db, save)
    names = {i["key"]: i["name"] for i in items(save.niche)}
    out = []
    for it in items(save.niche):
        r = have.get(it["key"])
        if it["key"] in done:
            status, progress = "concluida", 100.0
        elif r:
            total = max(1, r.day_done - r.day_started)
            status = "andamento"
            progress = round(min(99.9, (save.day - r.day_started + day_progress) / total * 100), 1)
        else:
            status, progress = ("disponivel" if all(k in done for k in it["requires"]) else "bloqueada"), 0.0
        unlocks = []
        if it["kind"] == "categoria":
            cat = it["key"].split(":")[1]
            unlocks = [f"os modelos da linha {C.CATEGORY_LABEL[cat]} de todas as peças pesquisadas"]
        else:
            pk = it["key"].split(":")[1]
            unlocks = [m.name for m in C.niche_models(save.niche) if m.part == pk]
        out.append({**it, "status": status, "progress": progress,
                    "day_done": r.day_done if r else None, "days_left": (r.day_done - save.day) if r and not r.done else None,
                    "requires_names": [names[k] for k in it["requires"]], "unlocks": unlocks})
    return {"items": out, "enabled": bool(save.research_v)}
