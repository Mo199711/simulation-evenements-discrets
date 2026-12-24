import numpy as np
import pytest

from src.simulation import (
    Config,
    Sujet,
    attente_mg1,
    charger_config,
    erlang_c_attente,
    occupation_theorique,
    repliquer,
    simuler,
)


@pytest.fixture(scope="module")
def cfg():
    return charger_config().avec(duree_h=400, echauffement_h=40)


def _file_simple(lam_h, duree_min, c):
    """Un seul sujet, aucune escalade : le niveau 1 est une file M/M/c."""
    s = Sujet("test", lam_h, (duree_min, 1.0, 1.0), (0.0, 0.0))
    return Config(sujets=(s,), agents=(c, 1, 1), part_vip=0.0, duree_h=4000, echauffement_h=200)


@pytest.mark.parametrize("lam_h, duree_min, c", [(4.0, 10.0, 1), (9.0, 10.0, 2)])
def test_attente_conforme_a_la_theorie_mmc(lam_h, duree_min, c):
    cfg = _file_simple(lam_h, duree_min, c)
    attentes = [simuler(cfg, g)[0]["attente_n1"].mean() for g in range(5)]
    theorie = erlang_c_attente(lam_h / 60, 1 / duree_min, c)
    assert np.mean(attentes) == pytest.approx(theorie, rel=0.10)


def test_erlang_c_mm1():
    # M/M/1 : Wq = rho / (mu - lambda)
    lam, mu = 0.5, 1.0
    assert erlang_c_attente(lam, mu, 1) == pytest.approx(0.5 / 0.5)


def test_occupation_simulee_proche_theorie(cfg):
    _, occ = simuler(cfg.avec(duree_h=3000, echauffement_h=100), 1)
    assert occ == pytest.approx(occupation_theorique(cfg), abs=0.04)


def test_coherence_des_tickets(cfg):
    df, occ = simuler(cfg, 3)
    assert df["fin"].notna().all()
    assert (df["sejour_min"] > 0).all()
    assert (df["attente_n1"] >= 0).all()
    # un ticket n'a d'attente au niveau k que s'il a atteint ce niveau
    assert df.loc[df["niveau_final"] == 1, ["attente_n2", "attente_n3"]].isna().all().all()
    assert df.loc[df["niveau_final"] == 3, "attente_n3"].notna().all()
    assert ((occ > 0) & (occ < 1)).all()


def test_taux_escalade(cfg):
    df, _ = simuler(cfg.avec(duree_h=3000), 4)
    for s in cfg.sujets:
        d = df[df["sujet"] == s.nom]
        assert (d["niveau_final"] >= 2).mean() == pytest.approx(s.p_escalade[0], abs=0.03)


def test_reproductible(cfg):
    a, _ = simuler(cfg, 7)
    b, _ = simuler(cfg, 7)
    assert a.equals(b)


def test_vip_attendent_moins(cfg):
    df, _ = simuler(cfg.avec(duree_h=2000), 5)
    assert df[df["vip"]]["attente_n3"].mean() < df[~df["vip"]]["attente_n3"].mean()


def test_agent_supplementaire_n3_reduit_le_sejour(cfg):
    ref = repliquer(cfg, n_rep=4)["sejour_moyen_h"].mean()
    plus = repliquer(cfg.avec(agents=(2, 2, 2)), n_rep=4)["sejour_moyen_h"].mean()
    assert plus < ref


def test_attente_niveau3_conforme_pollaczek_khinchine():
    cfg = charger_config().avec(duree_h=6000, echauffement_h=300, priorite_vip=False)
    attentes = [simuler(cfg, g)[0]["attente_n3"].mean() for g in range(4)]
    assert np.mean(attentes) == pytest.approx(attente_mg1(cfg, 2), rel=0.15)
