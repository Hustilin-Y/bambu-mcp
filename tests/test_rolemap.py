import json

import pytest
from roles_fixtures import part

from bambu_mcp.manifest import parse_manifest
from bambu_mcp.rolemap import RoleMapError, load, parse_sidecar, role_facts, save


def test_sidecar_ranges_and_zones(tmp_path):
    _, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest))
    assert rm.triangles == 12
    assert rm.ranges["bed"] == (0, 2) and rm.ranges["cosmetic"] == (2, 10) and rm.ranges["seam"] == (10, 12)
    assert rm.zones[0].role == "mating" and rm.zones[0].fit == "press" and not rm.zones[0].touches_cosmetic
    assert rm.areas_mm2["cosmetic"] == pytest.approx(2200) and rm.areas_mm2["seam"] == pytest.approx(600)


def test_sidecar_of_another_build_is_refused(tmp_path):
    _, sidecar, manifest = part(tmp_path)
    with pytest.raises(RoleMapError, match="other build"):
        parse_sidecar(sidecar, parse_manifest({**manifest, "file_sha256": "0" * 64}))


@pytest.mark.parametrize("change", [
    lambda d: d["faces"].reverse(),                              # not in role order
    lambda d: d["faces"][0].update(end=99),                      # past the triangles
    lambda d: d["faces"][0].update(role="pretty"),
    lambda d: d["zones"][0].update(bbox_mm=[[0, 0, 0], [1, 1, float("nan")]]),
    lambda d: d.update(schema=2),
    lambda d: d["zones"][0].update(bbox_mm=[[5, 0, 0], [1, 1, 1]]),
    lambda d: d["zones"][0].update(role="cosmetic"),
    lambda d: d["faces"][0].update(fit="snug"),
    lambda d: d.update(zones=[d["zones"][0]] * 1001),
    lambda d: d.update(triangles=0),
])
def test_bad_sidecars_are_refused(tmp_path, change):
    _, sidecar, manifest = part(tmp_path)
    data = json.loads(sidecar); change(data)
    with pytest.raises(RoleMapError):
        parse_sidecar(json.dumps(data).encode(), parse_manifest(manifest))


def test_oversized_and_non_json_sidecars_are_refused(tmp_path):
    _, _, manifest = part(tmp_path)
    m = parse_manifest(manifest)
    with pytest.raises(RoleMapError):
        parse_sidecar(b" " * (2 * 1024 * 1024 + 1), m)
    with pytest.raises(RoleMapError):
        parse_sidecar(b"\xff\xfe", m)
    with pytest.raises(RoleMapError):
        parse_sidecar(b"[1]", m)


def test_facts(tmp_path):
    path, sidecar, manifest = part(tmp_path, cosmetic_bottom=True)
    facts = role_facts(path, parse_sidecar(sidecar, parse_manifest(manifest)))
    assert facts.height_mm == pytest.approx(30)
    assert facts.seam_cover == pytest.approx(1.0)
    assert facts.cosmetic_bed_mm2 == pytest.approx(400)
    assert facts.cosmetic_top_mm2 == pytest.approx(400) and facts.cosmetic_topmost_mm2 == pytest.approx(400)
    assert 0.5 < facts.cosmetic_share < 1


def test_facts_without_seam_or_cosmetic_bottom(tmp_path):
    path, sidecar, manifest = part(tmp_path, seam_side=False)
    facts = role_facts(path, parse_sidecar(sidecar, parse_manifest(manifest)))
    assert facts.seam_cover == 0 and facts.cosmetic_bed_mm2 == 0
    assert facts.cosmetic_share == pytest.approx(2800 / 3200)


def test_facts_refuse_a_triangle_count_mismatch(tmp_path):
    path, sidecar, manifest = part(tmp_path)
    data = json.loads(sidecar); data["triangles"] = 14; data["faces"][-1]["end"] = 14
    with pytest.raises(RoleMapError, match="triangles"):
        role_facts(path, parse_sidecar(json.dumps(data).encode(), parse_manifest(manifest)))


def test_facts_refuse_components_and_a_foreign_file(tmp_path):
    import zipfile

    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest))
    with zipfile.ZipFile(path) as z:
        model = z.read("3D/3dmodel.model").decode()
    for name, text in (
        ("comp.3mf", model.replace("</object>", '<components><component objectid="2"/></components></object>')),
        ("doctype.3mf", model.replace("<model", '<!DOCTYPE x [<!ENTITY a "b">]><model', 1)),
    ):
        bad = tmp_path / name
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("3D/3dmodel.model", text)
        with pytest.raises(RoleMapError):
            role_facts(bad, rm)
    empty = tmp_path / "empty.3mf"
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("x.txt", "x")
    with pytest.raises(RoleMapError):
        role_facts(empty, rm)


def _with_item(tmp_path, name, path, item):
    import zipfile

    with zipfile.ZipFile(path) as z:
        model = z.read("3D/3dmodel.model").decode()
    out = tmp_path / name
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("3D/3dmodel.model", model.replace('<item objectid="1"/>', item))
    return out


@pytest.mark.parametrize("transform", ["1 0 0 0 1 0 0 0 1 0 0 0", "1.0 0 0 0 1 0 0 0 1.000 0 0 0"])
def test_facts_take_an_identity_build_transform(tmp_path, transform):
    # The same rule as slice_agent's compile._check_item: identity places the part as written.
    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest))
    same = _with_item(tmp_path, "same.3mf", path, f'<item objectid="1" transform="{transform}"/>')
    assert role_facts(same, rm) == role_facts(path, rm)


@pytest.mark.parametrize("transform", ["1 0 0 0 1 0 0 0 1 0 0 5", "x", "1 0 0", ""])
def test_facts_refuse_a_moving_build_transform(tmp_path, transform):
    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest))
    moved = _with_item(tmp_path, "moved.3mf", path, f'<item objectid="1" transform="{transform}"/>')
    with pytest.raises(RoleMapError, match="transformed"):
        role_facts(moved, rm)


def test_save_and_load_round_trip(tmp_path):
    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest)); facts = role_facts(path, rm)
    save(tmp_path / "job", sidecar, facts)
    assert load(tmp_path / "job") == (rm, facts) and load(tmp_path / "none") is None


def test_load_of_damaged_files_is_none(tmp_path):
    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest)); facts = role_facts(path, rm)
    save(tmp_path / "job", sidecar, facts)
    (tmp_path / "job" / "roles-facts.json").write_text("{", encoding="utf-8")
    assert load(tmp_path / "job") is None


# -- a part with copies: the role map describes one copy, every object is that copy ------------------


def test_facts_of_copies_are_one_copys(tmp_path):
    from roles_fixtures import copies_part

    one, one_sidecar, one_manifest = part(tmp_path, cosmetic_bottom=True)
    expected = role_facts(one, parse_sidecar(one_sidecar, parse_manifest(one_manifest)))
    path, sidecar, manifest = copies_part(tmp_path, 3, cosmetic_bottom=True)
    m = parse_manifest(manifest)
    assert role_facts(path, parse_sidecar(sidecar, m), copies=m.copies) == expected


def test_facts_of_copies_refuse_a_copy_that_differs(tmp_path):
    import zipfile

    from roles_fixtures import copies_part

    path, sidecar, manifest = copies_part(tmp_path, 2)
    m = parse_manifest(manifest)
    rm = parse_sidecar(sidecar, m)
    with zipfile.ZipFile(path) as z:
        model = z.read("3D/3dmodel.model").decode()
    last = model.rindex("</triangles>")
    odd = tmp_path / "odd.3mf"
    with zipfile.ZipFile(odd, "w") as z:
        z.writestr("3D/3dmodel.model", model[:last] + '<triangle v1="0" v2="1" v3="2"/>' + model[last:])
    with pytest.raises(RoleMapError, match="triangles"):
        role_facts(odd, rm, copies=2)
    with pytest.raises(RoleMapError, match="more than one mesh"):
        role_facts(path, rm)                                   # without copies: one mesh, as before
    with pytest.raises(RoleMapError, match="3 copies"):
        role_facts(path, rm, copies=3)


def test_facts_of_copies_refuse_a_turned_copy(tmp_path):
    import zipfile

    from roles_fixtures import copies_part

    path, sidecar, manifest = copies_part(tmp_path, 2)
    rm = parse_sidecar(sidecar, parse_manifest(manifest))
    with zipfile.ZipFile(path) as z:
        model = z.read("3D/3dmodel.model").decode()
    turned = tmp_path / "turned.3mf"
    with zipfile.ZipFile(turned, "w") as z:
        z.writestr("3D/3dmodel.model", model.replace('transform="1 0 0 0 1 0 0 0 1 60', 'transform="0 1 0 -1 0 0 0 0 1 60'))
    with pytest.raises(RoleMapError, match="transformed"):
        role_facts(turned, rm, copies=2)
