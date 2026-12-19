"""Descriptive paired comparison against the same sizing of Momentum 48."""

import json
from dataclasses import replace

import numpy as np

from .run import EDGES, OUT, Case, play, summary, write
from .validate import bootstrap


def main():
    rows = json.loads((OUT / "journal.json").read_bytes())
    ref = json.loads((OUT / "validation.json").read_bytes())
    lookup = {r["key"]: r for r in rows}
    pairs = {}
    for key, v in ref.items():
        row = lookup[key]
        c = Case(**row["case"])
        base = replace(
            c, rule="M48", tf="4H", mode=c.mode if c.mode in ("vol", "risk") else "base"
        )
        assert base.key == v["control"]
        oos = summary(play(base, start=EDGES[4]))
        windows = [
            summary(play(base, start=a, end=b)) for a, b in zip(EDGES[4:], EDGES[5:])
        ]
        gains = np.array(v["oos"]["months"])
        bench = np.array(oos["months"])
        relative_growth = 100 * ((100 + gains) / (100 + bench) - 1)
        effect = bootstrap(relative_growth, len(rows))
        pairs[key] = dict(
            control=base.key,
            oos=oos,
            windows=windows,
            better=sum(
                w["final"] > b["final"] for w, b in zip(row["folds"][4:], windows)
            ),
            p=effect["p"],
            adjusted=effect["adjusted"],
        )
    write(OUT / "paired.json", pairs)


if __name__ == "__main__":
    main()


def chart():
    """Two independent starts with a common vertical scale, no interpolated market series."""
    rows = json.loads((OUT / "journal.json").read_bytes())
    key = "F-4H-Fade-B-risk-0.5x1"
    main = next(r for r in rows if r["key"] == key)
    candidate = json.loads((OUT / "validation.json").read_bytes())[key]
    base = json.loads((OUT / "paired.json").read_bytes())[key]
    runs = [(main["full"], candidate["matched"]), (candidate["oos"], base["oos"])]

    def label(x, y, s, size=15, fill="#334155", weight=400, anchor="start"):
        return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{fill}" font-weight="{weight}">{s}</text>'

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="438" viewBox="0 0 1160 438" role="img" aria-labelledby="title">',
        '<title id="title">Стоимость двух независимых счетов V04 и контрольных счетов Momentum 48 на конец каждого месяца</title>',
        '<rect width="1160" height="438" fill="#f8fafc"/>',
        '<g font-family="Segoe UI, Arial, sans-serif">',
        label(34, 40, "Как дата старта меняет результат", 25, "#0f172a", 700),
        label(
            34,
            68,
            "Конец месяца, USDT   ·   Риск 0,5% на вход   ·   Плечо ×1   ·   Long + Short",
            16,
        ),
    ]
    colors = ["#00736b", "#7347b4"]
    for i, desc in enumerate(["V04, выход при 2%", "Momentum 48, выход при 0%"]):
        x = 635 + 220 * i
        svg.extend(
            [
                f'<rect x="{x}" y="33" width="17" height="4" fill="{colors[i]}"/>',
                label(x + 25, 40, desc, 15, colors[i], 600),
            ]
        )
    for col, pair in enumerate(runs):
        x = 72 + 568 * col
        year = 2022 + 2 * col
        svg.append(
            label(x, 111, f"Новый счёт с января {year} года", 19, "#142c46", 600)
        )
        n = len(pair[0]["balances"])

        def height(v):
            return 374 - (v - 50) * 0.98

        for amount in (100, 150, 200, 250, 300):
            y = height(amount)
            svg.extend(
                [
                    label(x - 10, y + 5, amount, 13, anchor="end"),
                    f'<path d="M{x} {y}h430" stroke="#cbd5e1" stroke-dasharray="4 4"/>',
                ]
            )
        for m in range(0, n, 12):
            svg.append(label(x + 430 * m / n, 395, year + m // 12, 14, anchor="middle"))
        last = [height(p["final"]) for p in pair]
        for j, run in enumerate(pair):
            pts = " ".join(
                f"{x + 430 * t / n:.2f},{height(v):.2f}"
                for t, v in enumerate([100] + run["balances"])
            )
            y = last[j]
            offset = (
                (13 if y > last[1 - j] else -10) if abs(last[0] - last[1]) < 20 else 0
            )
            svg.extend(
                [
                    f'<polyline points="{pts}" fill="none" stroke="{colors[j]}" stroke-width="2.7" stroke-linejoin="round"/>',
                    f'<circle cx="{x + 430}" cy="{y}" r="4" fill="{colors[j]}"/>',
                    label(
                        x + 440,
                        y + 5 + offset,
                        ("%.2f" % run["final"]).replace(".", ","),
                        16,
                        colors[j],
                        700,
                    ),
                ]
            )
    svg.extend(
        [
            label(
                34,
                425,
                "Оба периода заканчиваются 30 ноября 2026 года. Для каждого расчёта стартовый капитал равен 100 USDT.",
                14,
            ),
            "</g></svg>",
        ]
    )
    (OUT / "comparison.svg").write_text("\n".join(svg), encoding="utf-8")
