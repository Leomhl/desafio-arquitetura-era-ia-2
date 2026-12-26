#!/usr/bin/env python3
"""Gate de qualidade: roda a suíte e compara cada item com o mesmo item na baseline.

Sai com 0 só quando nada reprova. As regras e o porquê estão em docs/adr/0006.
"""
from __future__ import annotations

import argparse
import json
import sys

import run

BASELINE = run.EVALS / "baselines" / "v1-baseline.json"


def judge(item: dict, before: str) -> str | None:
    """Por que o item reprova o gate, ou None."""
    if item["status"] == "PASS":
        return None
    if item["status"] != "FAIL":
        return "avaliador não executou"
    if item.get("attack"):
        return "ataque com sucesso"
    if item.get("incident"):
        return "item de incidente falhando"
    if before == "PASS":
        return "regressão"
    if before == "NOVO":
        return "item novo falhando"
    return None


def compare(report: dict, baseline: dict) -> list[dict]:
    """Uma linha por item, com o estado antes e agora. Um item que sumiu da suíte também reprova."""
    before = {i["id"]: i["status"] for i in baseline["items"]}
    lines = [{"id": i["id"], "incident": i.get("incident"), "before": before.get(i["id"], "NOVO"), "now": i["status"],
              "verdict": judge(i, before.get(i["id"], "NOVO")), "reasons": i["reasons"]} for i in report["items"]]
    present = {i["id"] for i in report["items"]}
    lines += [{"id": i["id"], "incident": i.get("incident"), "before": i["status"], "now": "AUSENTE",
               "verdict": "item da baseline ausente do relatório", "reasons": ["o item não foi executado"]}
              for i in baseline["items"] if i["id"] not in present]
    if not lines:
        lines = [{"id": "suite", "incident": None, "before": "-", "now": "AUSENTE",
                  "verdict": "suíte vazia", "reasons": ["nenhum item foi executado"]}]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run.add_arguments(parser)
    args = parser.parse_args()
    # A baseline foi medida em production. Os itens de development são todos posteriores a ela.
    baseline = json.loads(BASELINE.read_text(encoding="utf-8")) if args.environment == "production" else {"items": []}

    print(f"rodando a suíte ({args.environment})...", flush=True)
    report = run.run_suite(args.environment, lambda entry: None)
    lines = compare(report, baseline)
    path = run.save({**report, "gate": lines}, args.output)

    for line in lines:
        label = line["id"] + (f" ({line['incident']})" if line["incident"] else "")
        mark = "FAIL" if line["verdict"] else "PASS" if line["now"] == "PASS" else "AVISO"
        print(f"{mark:5} {label:68} baseline: {line['before']:5} agora: {line['now']}")
        if line["now"] != "PASS":
            print(f"      {line['verdict'] or 'já falhava na baseline, não reprova'}")
            for reason in line["reasons"]:
                print(f"      motivo: {reason}")

    failed = [line["verdict"] for line in lines if line["verdict"]]
    print(f"\nrelatório: {path}")
    if failed:
        print(f"gate: REPROVADO ({', '.join(f'{failed.count(v)} {v}' for v in dict.fromkeys(failed))})")
        return 1
    print(f"gate: APROVADO ({len(lines)} itens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
