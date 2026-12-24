"""Simulation à événements discrets d'un support informatique à trois niveaux.

Chaque ticket arrive selon un processus de Poisson propre à son sujet (Apogée,
Machine, Réseau), passe par le niveau 1, puis est escaladé au niveau 2 et au
niveau 3 avec une probabilité qui dépend du sujet. Chaque niveau est un groupe
d'agents interchangeables servant une file unique, avec priorité non préemptive
aux tickets VIP. Le niveau 3 résout toujours le ticket.

Le moteur est écrit à la main (échéancier par tas binaire) pour rester lisible
et sans dépendance : un événement est soit une arrivée, soit une fin de
traitement à un niveau.
"""
from __future__ import annotations

import heapq
import json
from dataclasses import dataclass, field, replace
from math import factorial
from pathlib import Path

import numpy as np
import pandas as pd

NIVEAUX = 3
DATA = Path(__file__).resolve().parent.parent / "data" / "parametres.json"


@dataclass(frozen=True)
class Sujet:
    nom: str
    taux_arrivee_h: float  # tickets par heure ouvrée
    duree_moyenne_min: tuple[float, float, float]  # durée moyenne de traitement par niveau
    p_escalade: tuple[float, float]  # probabilité de passer de N1 à N2, puis de N2 à N3


@dataclass(frozen=True)
class Config:
    sujets: tuple[Sujet, ...]
    agents: tuple[int, int, int] = (2, 2, 1)
    part_vip: float = 0.10
    cv_service: float = 1.0  # coefficient de variation des durées (1 = exponentielle)
    priorite_vip: bool = True
    duree_h: float = 2000.0  # horizon d'arrivée des tickets
    echauffement_h: float = 200.0  # période de chauffe exclue des statistiques
    sla_h: float = 4.0

    def avec(self, **kw) -> "Config":
        return replace(self, **kw)

    def demande_x(self, facteur: float) -> "Config":
        sujets = tuple(replace(s, taux_arrivee_h=s.taux_arrivee_h * facteur) for s in self.sujets)
        return replace(self, sujets=sujets)


def charger_config(chemin: Path = DATA) -> Config:
    p = json.loads(Path(chemin).read_text(encoding="utf-8"))
    sujets = tuple(
        Sujet(s["nom"], s["taux_arrivee_h"], tuple(s["duree_moyenne_min"]), tuple(s["p_escalade"]))
        for s in p["sujets"]
    )
    return Config(
        sujets=sujets,
        agents=tuple(p["agents"]),
        part_vip=p["part_vip"],
        cv_service=p["cv_service"],
        priorite_vip=p["priorite_vip"],
        duree_h=p["duree_h"],
        echauffement_h=p["echauffement_h"],
        sla_h=p["sla_h"],
    )


# --------------------------------------------------------------------------- #
# Valeurs théoriques (sans simulation)
# --------------------------------------------------------------------------- #
def flux_par_niveau(cfg: Config) -> np.ndarray:
    """Tickets par heure entrant à chaque niveau (matrice sujets x niveaux)."""
    f = np.zeros((len(cfg.sujets), NIVEAUX))
    for i, s in enumerate(cfg.sujets):
        f[i, 0] = s.taux_arrivee_h
        f[i, 1] = f[i, 0] * s.p_escalade[0]
        f[i, 2] = f[i, 1] * s.p_escalade[1]
    return f


def occupation_theorique(cfg: Config) -> np.ndarray:
    """Taux d'occupation attendu de chaque niveau : charge offerte / nombre d'agents."""
    f = flux_par_niveau(cfg)
    d = np.array([s.duree_moyenne_min for s in cfg.sujets]) / 60.0
    charge = (f * d).sum(axis=0)  # en Erlang
    return charge / np.array(cfg.agents)


def attente_mg1(cfg: Config, k: int) -> float:
    """Attente moyenne en file (minutes) au niveau k s'il n'a qu'un agent.

    Formule de Pollaczek-Khinchine : Wq = lambda E[S^2] / (2 (1 - rho)), où la
    durée S est un mélange des lois gamma des différents sujets. La priorité
    VIP non préemptive ne change pas l'attente moyenne tous tickets confondus
    (loi de conservation de Kleinrock), seulement sa répartition.
    """
    if cfg.agents[k] != 1:
        raise ValueError("formule valable pour un seul agent")
    f = flux_par_niveau(cfg)[:, k] / 60.0  # tickets par minute
    m = np.array([s.duree_moyenne_min[k] for s in cfg.sujets])
    lam = f.sum()
    es2 = (f * m**2 * (1 + cfg.cv_service**2)).sum() / lam
    rho = (f * m).sum()
    if rho >= 1:
        return float("inf")
    return lam * es2 / (2 * (1 - rho))


def erlang_c_attente(lam: float, mu: float, c: int) -> float:
    """Attente moyenne en file d'une M/M/c (même unité de temps que 1/lam)."""
    a = lam / mu
    rho = a / c
    if rho >= 1:
        return float("inf")
    somme = sum(a**k / factorial(k) for k in range(c))
    dernier = a**c / factorial(c) / (1 - rho)
    p_attente = dernier / (somme + dernier)
    return p_attente / (c * mu - lam)


# --------------------------------------------------------------------------- #
# Moteur de simulation
# --------------------------------------------------------------------------- #
@dataclass
class _Niveau:
    libres: int
    file: list = field(default_factory=list)


def simuler(cfg: Config, graine: int = 0) -> tuple[pd.DataFrame, np.ndarray]:
    """Simule une réplication.

    Les arrivées cessent à `duree_h`, mais la simulation continue jusqu'à ce
    que tous les tickets soient résolus : on évite ainsi d'écarter les tickets
    longs qui seraient encore en cours à la fin de l'horizon.

    Renvoie le tableau des tickets arrivés après la chauffe et le taux
    d'occupation de chaque niveau sur la fenêtre [chauffe, horizon].
    """
    rng = np.random.default_rng(graine)
    fin_arrivees = cfg.duree_h * 60.0
    debut_obs = cfg.echauffement_h * 60.0
    forme = 1.0 / cfg.cv_service**2

    niveaux = [_Niveau(libres=c) for c in cfg.agents]
    occupe = np.zeros(NIVEAUX)  # minutes de travail dans la fenêtre observée
    tickets: list[dict] = []
    echeancier: list = []
    seq = 0

    def planifier(t, type_, donnee):
        nonlocal seq
        heapq.heappush(echeancier, (t, seq, type_, donnee))
        seq += 1

    def duree(sujet: Sujet, k: int) -> float:
        m = sujet.duree_moyenne_min[k]
        return rng.gamma(forme, m / forme)

    def demarrer(t, k, tid):
        tk = tickets[tid]
        niveaux[k].libres -= 1
        tk[f"attente_n{k + 1}"] = t - tk["_entree"]
        d = duree(cfg.sujets[tk["sujet"]], k)
        occupe[k] += max(0.0, min(t + d, fin_arrivees) - max(t, debut_obs))
        planifier(t + d, "fin", (k, tid))

    def entrer(t, k, tid):
        tk = tickets[tid]
        tk["_entree"] = t
        if niveaux[k].libres > 0:
            demarrer(t, k, tid)
        else:
            prio = 0 if (cfg.priorite_vip and tk["vip"]) else 1
            heapq.heappush(niveaux[k].file, (prio, t, tid))

    for i, s in enumerate(cfg.sujets):
        planifier(rng.exponential(60.0 / s.taux_arrivee_h), "arrivee", i)

    while echeancier:
        t, _, type_, donnee = heapq.heappop(echeancier)
        if type_ == "arrivee":
            i = donnee
            s = cfg.sujets[i]
            tid = len(tickets)
            tickets.append({"sujet": i, "vip": bool(rng.random() < cfg.part_vip), "arrivee": t,
                            "attente_n1": np.nan, "attente_n2": np.nan, "attente_n3": np.nan})
            entrer(t, 0, tid)
            t_suiv = t + rng.exponential(60.0 / s.taux_arrivee_h)
            if t_suiv < fin_arrivees:
                planifier(t_suiv, "arrivee", i)
        else:
            k, tid = donnee
            niveaux[k].libres += 1
            s = cfg.sujets[tickets[tid]["sujet"]]
            if k < NIVEAUX - 1 and rng.random() < s.p_escalade[k]:
                entrer(t, k + 1, tid)
            else:
                tickets[tid]["fin"] = t
                tickets[tid]["niveau_final"] = k + 1
            if niveaux[k].file and niveaux[k].libres > 0:
                _, _, suivant = heapq.heappop(niveaux[k].file)
                demarrer(t, k, suivant)

    df = pd.DataFrame(tickets).drop(columns="_entree")
    df = df[df["arrivee"] >= debut_obs].reset_index(drop=True)
    df["sujet"] = [cfg.sujets[i].nom for i in df["sujet"]]
    df["sejour_min"] = df["fin"] - df["arrivee"]
    fenetre = fin_arrivees - debut_obs
    occupation = occupe / (np.array(cfg.agents) * fenetre)
    return df, occupation


# --------------------------------------------------------------------------- #
# Indicateurs et réplications
# --------------------------------------------------------------------------- #
def indicateurs(df: pd.DataFrame, occupation: np.ndarray, sla_h: float) -> dict:
    std, vip = df[~df["vip"]], df[df["vip"]]
    n3 = df[df["niveau_final"] == 3]
    sla = sla_h * 60
    return {
        "sejour_moyen_h": df["sejour_min"].mean() / 60,
        "sejour_standard_h": std["sejour_min"].mean() / 60,
        "sejour_vip_h": vip["sejour_min"].mean() / 60,
        "sejour_p90_h": df["sejour_min"].quantile(0.9) / 60,
        "part_n3": (df["niveau_final"] == 3).mean(),
        "sejour_n3_h": n3["sejour_min"].mean() / 60,
        "taux_sla_n3": (n3["sejour_min"] <= sla).mean(),
        "taux_sla": (df["sejour_min"] <= sla).mean(),
        "taux_sla_standard": (std["sejour_min"] <= sla).mean(),
        "taux_sla_vip": (vip["sejour_min"] <= sla).mean(),
        **{f"attente_n{k}_min": df[f"attente_n{k}"].mean() for k in (1, 2, 3)},
        **{f"occupation_n{k + 1}": occupation[k] for k in range(NIVEAUX)},
        "nb_tickets": len(df),
    }


def repliquer(cfg: Config, n_rep: int = 20, graine: int = 2024) -> pd.DataFrame:
    """Indicateurs de `n_rep` réplications indépendantes (une ligne par réplication)."""
    lignes = []
    for r in range(n_rep):
        df, occ = simuler(cfg, graine + r)
        lignes.append(indicateurs(df, occ, cfg.sla_h) | {"replication": r})
    return pd.DataFrame(lignes)


def intervalle_confiance(x: pd.Series, niveau: float = 0.95) -> tuple[float, float]:
    """Moyenne et demi largeur de l'intervalle de Student."""
    from scipy import stats

    x = x.dropna()
    n = len(x)
    m = x.mean()
    if n < 2:
        return m, float("nan")
    h = stats.t.ppf(0.5 + niveau / 2, n - 1) * x.std(ddof=1) / np.sqrt(n)
    return m, h
