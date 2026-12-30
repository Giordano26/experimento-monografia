"""O uso de CPU que VAL13 julga (SPEC 7.4, `recursos`)."""

from experimento import coletor, configuracao

CONFIG = configuracao.carregar()


def test_val13_a_cpu_e_a_porcentagem_da_cota_de_cada_conteiner(tmp_path, monkeypatch):
    """2 s de CPU em 1 s: B, com 4 CPUs, usou 50%; o gerador, com 2, usou 100%."""
    c = coletor.Coletor(CONFIG, "x")
    c._pastas = {"gateway": tmp_path, "gerador": tmp_path}
    (tmp_path / "memory.current").write_text("1048576")
    (tmp_path / "memory.events").write_text("oom_kill 0\n")
    agora = [0]
    monkeypatch.setattr(coletor.time, "monotonic_ns", lambda: agora[0])
    for segundo, uso_us in ((0, 0), (1, 2_000_000)):
        agora[0] = segundo * 1_000_000_000
        (tmp_path / "cpu.stat").write_text(f"usage_usec {uso_us}\n")
        c._amostrar()
    assert {li["processo"]: li["cpu_pct_da_cota"] for li in c.linhas[2:]} == {"gateway": 50, "gerador": 100}
