"""Revisión de archivos dañados y su eliminación con respaldo."""

import synth
from dawn_tool.check import damaged as dm
from dawn_tool.index.indexer import Index
from dawn_tool.index.resolver import resolve

BUENO = synth.make_chunky([synth.Data("FBIF", b"info", name="FileBurnInfo")])
ROTO = BUENO[:-2]          # el chunk dice medir más de lo que queda


def _juego(tmp_path):
    keys = [("UIName", "MiMod"), ("Playable", "1"), ("ModFolder", "MiMod"), ("DataFolder.1", "Data"),
            ("ArchiveFile.1", "MiMod"), ("RequiredMod.1", "DXP2")]
    archivos = {
        "Data/art/ebps/bueno.whm": BUENO,
        "Data/art/ebps/roto.rtx": ROTO,
        "Data/sound/vacio.fda": b"",
        "Data/art/ebps/races/chaos/troops/chaos_marine.whm": ROTO,   # el juego base tiene otra versión
        "MiMod.sga": synth.make_sga({"art/events/en_sga.events": b"no es chunky"}),
    }
    return synth.make_game(tmp_path / "juego", extra_modules={"MiMod": (keys, archivos)})


def test_revisar_y_eliminar_con_deshacer(tmp_path, monkeypatch):
    from dawn_tool import config
    monkeypatch.setattr(config, "backup_dir", lambda: tmp_path / "resp")
    g = _juego(tmp_path)
    idx = Index.build(resolve(g, "MiMod"))
    malos = {d.path: d for d in dm.scan(idx)}
    assert set(malos) == {"art/ebps/roto.rtx", "sound/vacio.fda", "art/events/en_sga.events",
                          "art/ebps/races/chaos/troops/chaos_marine.whm"}
    assert malos["sound/vacio.fda"].error == "archivo vacío (0 bytes)"
    assert "Relic Chunky" in malos["art/events/en_sga.events"].error
    assert not malos["art/events/en_sga.events"].removable
    assert malos["art/ebps/races/chaos/troops/chaos_marine.whm"].fallback == "W40k"
    assert malos["art/ebps/roto.rtx"].fallback is None
    plan = dm.plan_delete(idx, list(malos.values()))
    assert {p.rel for p in plan.preview()} == {
        "MiMod/Data/art/ebps/roto.rtx", "MiMod/Data/sound/vacio.fda",
        "MiMod/Data/art/ebps/races/chaos/troops/chaos_marine.whm"}
    tx = plan.apply()
    assert not (g / "MiMod/Data/art/ebps/roto.rtx").exists()
    i2 = Index.build(resolve(g, "MiMod"))
    assert {d.path for d in dm.scan(i2)} == {"art/events/en_sga.events"}
    tx.undo()
    assert (g / "MiMod/Data/art/ebps/roto.rtx").read_bytes() == ROTO
    idx.close()
    i2.close()
