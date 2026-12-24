"""Lance les scénarios de simulation et écrit les résultats dans results/."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.simulation import (
    attente_mg1,
    charger_config,
    flux_par_niveau,
    intervalle_confiance,
    occupation_theorique,
    repliquer,
)

OUT = Path(__file__).parent / "results"
N_REP = 20


def scenarios(ref):
    return [
        ("Référence (2/2/1 agents)", ref),
        ("+1 agent niveau 1", ref.avec(agents=(3, 2, 1))),
        ("+1 agent niveau 2", ref.avec(agents=(2, 3, 1))),
        ("+1 agent niveau 3", ref.avec(agents=(2, 2, 2))),
        ("Sans priorité VIP", ref.avec(priorite_vip=False)),
        ("Demande +20 %", ref.demande_x(1.2)),
        ("Demande +20 % et +1 agent N3", ref.demande_x(1.2).avec(agents=(2, 2, 2))),
    ]


COLONNES = [
    "sejour_moyen_h", "sejour_standard_h", "sejour_vip_h", "sejour_p90_h",
    "part_n3", "sejour_n3_h", "taux_sla_n3",
    "taux_sla", "taux_sla_standard", "taux_sla_vip",
    "attente_n1_min", "attente_n2_min", "attente_n3_min",
    "occupation_n1", "occupation_n2", "occupation_n3",
]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    ref = charger_config()

    # Charge théorique de la configuration de référence
    flux = flux_par_niveau(ref)
    charge = pd.DataFrame(
        {
            "niveau": [1, 2, 3],
            "tickets_par_heure": flux.sum(axis=0).round(3),
            "agents": ref.agents,
            "occupation_theorique": occupation_theorique(ref).round(3),
            "attente_theorique_min": [np.nan, np.nan, round(attente_mg1(ref, 2), 1)],
        }
    )
    charge.to_csv(OUT / "charge_theorique.csv", index=False)

    resume, brut = [], []
    for nom, cfg in scenarios(ref):
        reps = repliquer(cfg, n_rep=N_REP)
        reps.insert(0, "scenario", nom)
        brut.append(reps)
        ligne = {"scenario": nom, "agents": "/".join(map(str, cfg.agents))}
        for col in COLONNES:
            m, h = intervalle_confiance(reps[col])
            ligne[col] = round(m, 4)
            ligne[col + "_ic95"] = round(h, 4)
        ligne["tickets_par_replication"] = int(reps["nb_tickets"].mean())
        resume.append(ligne)
        print(f"{nom:32s} séjour {ligne['sejour_moyen_h']:.2f} h ± {ligne['sejour_moyen_h_ic95']:.2f}"
              f" | SLA 4 h {100 * ligne['taux_sla']:.1f} %"
              f" | occupation {ligne['occupation_n1']:.2f}/{ligne['occupation_n2']:.2f}/{ligne['occupation_n3']:.2f}")
    resume = pd.DataFrame(resume)
    resume.to_csv(OUT / "scenarios.csv", index=False)
    pd.concat(brut).to_csv(OUT / "replications.csv", index=False)

    figure(resume)
    print("\nCharge théorique :\n" + charge.to_string(index=False))


def figure(r: pd.DataFrame) -> None:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 6), gridspec_kw={"width_ratios": [1.35, 1]})
    y = np.arange(len(r))[::-1]
    hb = 0.38
    a1.barh(y + hb / 2, r["sejour_standard_h"], hb, xerr=r["sejour_standard_h_ic95"],
            color="#2B6CB0", label="Tickets standard", capsize=3)
    a1.barh(y - hb / 2, r["sejour_vip_h"], hb, xerr=r["sejour_vip_h_ic95"],
            color="#D69E2E", label="Tickets VIP", capsize=3)
    a1.set_yticks(y, r["scenario"])
    a1.set_xlabel("Temps de résolution moyen (heures ouvrées), IC 95 %")
    a1.set_title("Temps de résolution par scénario")
    a1.grid(axis="x", alpha=0.3)
    a1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.11), ncol=2, frameon=False)

    couleurs = ["#90CDF4", "#4299E1", "#2C5282"]
    for k in range(3):
        a2.barh(y + (1 - k) * 0.26, r[f"occupation_n{k + 1}"], 0.26, color=couleurs[k], label=f"Niveau {k + 1}")
    a2.axvline(0.85, color="#C53030", ls="--", lw=1)
    a2.text(0.855, y.max() + 0.45, "85 %", color="#C53030", fontsize=9)
    a2.set_yticks(y, [""] * len(r))
    a2.set_xlim(0, 1)
    a2.set_xlabel("Taux d'occupation des agents")
    a2.set_title("Occupation par niveau de support")
    a2.grid(axis="x", alpha=0.3)
    a2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.11), ncol=3, frameon=False)
    fig.suptitle(f"Support informatique à trois niveaux : {N_REP} réplications par scénario", fontsize=13)
    fig.tight_layout()
    fig.savefig(OUT / "scenarios.png", dpi=150)


if __name__ == "__main__":
    main()
