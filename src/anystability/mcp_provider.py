"""ANYstability operations for the ``anyxmcp`` provider contract, version 1.

Exposes what the CLI and API offer: capability status, the analytical reference
box (hydrostatics and fixed-attitude vertical equilibrium), the development-only
ANYgeometry H1 query, and floating equilibrium / GZ on a saved engineering study.
No result carries production, statutory or certified qualification.

This module is transport-neutral data plus a session object: it imports no MCP
or LLM library and nothing of the host.  Optional packages are reached only
through the owner functions when an operation runs.  Nothing is written.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


class ProviderError(ValueError):
    """A typed refusal."""

    def __init__(self, code: str, message: str, path: str | None = None,
                 details: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.path = path
        self.details = dict(details or {})


def _schema(properties: dict, required: tuple = ()) -> dict:
    return {"type": "object", "additionalProperties": False, "properties": properties,
            "required": list(required)}


def _text(description: str) -> dict:
    return {"type": "string", "description": description}


def _number(description: str, **bounds: float) -> dict:
    return {"type": "number", "description": description, **bounds}


_PAGE = {
    "limit": {"type": "integer", "minimum": 1, "maximum": 500,
              "description": "points, failures and openings returned, default 50"},
    "offset": {"type": "integer", "minimum": 0, "description": "points, failures and openings skipped, default 0"},
}
_BOX = _schema({name: _number(f"box {name[:-2]}, m", exclusiveMinimum=0)
                for name in ("length_m", "breadth_m", "height_m")}, ("length_m", "breadth_m", "height_m"))
_BOX["description"] = "reference box, body origin at the centre of the bottom face; z up"
_MASS = _schema({
    "item_id": _text("unique name"),
    "mass_kg": _number("mass, kg", exclusiveMinimum=0),
    "cg_body_m": {"type": "array", "items": _number("m"), "minItems": 3, "maxItems": 3,
                  "description": "centre of gravity x forward, y port, z up, m"},
    "source": _text("where the value comes from"),
    "covers": {"type": "array", "items": _text("component"), "minItems": 1,
               "description": "physical components included; none may appear twice"},
}, ("item_id", "mass_kg", "cg_body_m", "source", "covers"))
_PROJECT = {
    "project_path": _text("project input JSON (the CLI import-json format); instead of the four fields below"),
    "box": _BOX,
    "masses": {"type": "array", "items": _MASS, "minItems": 1, "maxItems": 200, "description": "mass items"},
    "water_density_kg_m3": _number("water density, kg/m^3", exclusiveMinimum=0),
    "gravity_m_s2": _number("gravity, m/s^2", exclusiveMinimum=0),
    "allow_reference": {"type": "boolean", "description": "must be true: the box is analytical reference data"},
}
_INLINE = ("box", "masses", "water_density_kg_m3", "gravity_m_s2")
_STUDY = _text("saved engineering study JSON; its owner_wheel must be an absolute path under the server root")

_OPERATIONS = (
    {"name": "capabilities", "effect": "read",
     "summary": "Capability and geometry-provider admission status as the package reports it",
     "input_schema": _schema({})},
    {"name": "reference_hydrostatics", "effect": "read",
     "summary": "Upright analytical box at a draft: volume, CB, waterplane, BM and weight/buoyancy state",
     "input_schema": _schema({**_PROJECT, "draft_m": _number("waterplane height above the body origin, m")},
                             ("allow_reference", "draft_m"))},
    {"name": "reference_equilibrium", "effect": "read",
     "summary": "Draft of the analytical box for its mass at zero heel and trim (vertical balance only)",
     "input_schema": _schema(dict(_PROJECT), ("allow_reference",))},
    {"name": "h1_query", "effect": "compute",
     "summary": "Development-only ANYgeometry H1 hydrostatics at one draft, heel and trim (pinned owner)",
     "input_schema": _schema({
         "snapshot_path": _text("H1 geometry snapshot JSON; give this or b1"),
         "b1": {"type": "boolean", "description": "true: the owner's B1 half-hull fixture"},
         "draft_m": _number("body-origin waterplane offset, m (not a draught-mark reading)"),
         "heel_rad": _number("heel, rad"),
         "trim_rad": _number("trim, rad"),
         "order": {"type": "integer", "minimum": 4, "maximum": 48, "description": "quadrature order, default 24"},
         "rtol": _number("order-doubling acceptance, default 1e-8", minimum=1e-12, maximum=1e-4),
         "allow_development": {"type": "boolean", "description": "must be true: estimates, not certified"},
     }, ("draft_m", "heel_rad", "trim_rad", "allow_development"))},
    {"name": "equilibrium", "effect": "compute",
     "summary": "Floating equilibrium of a saved engineering study (pinned ANYgeometry owner)",
     "input_schema": _schema({"study_path": _STUDY}, ("study_path",))},
    {"name": "gz_curve", "effect": "compute",
     "summary": "GZ curve of a saved engineering study: sampled points and metrics (pinned owner)",
     "input_schema": _schema({
         "study_path": _STUDY,
         "profile": {"type": "string", "enum": ["preview", "full"],
                     "description": "preview: few heels, 90 s budget; full: -60..60 deg, 600 s"},
         "mode": {"type": "string", "enum": ["free_trim", "fixed_trim"], "description": "trim treatment; fixed_trim needs fixed_trim_rad"},
         "fixed_trim_rad": _number("trim, rad; required with fixed_trim, refused with free_trim"),
         "heels_rad": {"type": "array", "items": _number("rad"), "minItems": 1, "maxItems": 241,
                       "description": "heels to sample, rad; default is the profile's schedule"},
         "limit": _PAGE["limit"],
     }, ("study_path", "profile", "mode"))},
    {"name": "result", "effect": "read",
     "summary": "Page the points, metrics and failures of the latest run, an earlier run or a saved study result",
     "input_schema": _schema({"study_path": _text("saved study with a result; omit for a run of this session"),
                              "result_identity": _text("result_identity of an earlier run; omit for the latest run"),
                              "list_runs": {"type": "boolean", "description": "true lists only the runs still held"},
                              **_PAGE})},
)

_RESULTS_HELD = 8

_GUIDE = (
    "Static stability development code; nothing here is production, statutory or certified. SI; body x "
    "forward, y port, z up; angles rad. Reference box: analytical, upright, vertical balance only "
    "(heel/trim not solved). h1_query: quadrature estimates, no error bounds; needs ANYgeometry pinned "
    "for H1 (0.4.5). equilibrium, gz_curve: engineering estimates on a study saved by the package API; "
    "need numpy and the pinned ANYgeometry 0.4.8 install plus its wheel; the two pins need separate "
    "environments. The capability matrix lists free-floating and GZ as not implemented/not qualified "
    "although the CLI has these commands: treat such results as unqualified. No criteria or rule check. "
    "result shows the latest run that returned a result, also an incomplete one; the last 8 stay available by "
    "result_identity (list_runs names them). "
    "Results are not saved."
)


def _check(path: str, spec: Mapping[str, Any], value: Any) -> None:
    kind = spec["type"]
    if kind == "object":
        if not isinstance(value, Mapping):
            raise ProviderError("BAD_ARGUMENTS", f"{path}: must be an object", path)
        unknown = sorted(set(value) - set(spec["properties"]))
        if unknown:
            raise ProviderError("BAD_ARGUMENTS", f"{path}: unknown argument(s) {', '.join(unknown)}", path)
        missing = [key for key in spec["required"] if key not in value]
        if missing:
            raise ProviderError("BAD_ARGUMENTS", f"{path}: missing argument(s) {', '.join(missing)}", path)
        for key, child in value.items():
            _check(f"{path}.{key}", spec["properties"][key], child)
        return
    if kind == "array":
        ok = (isinstance(value, list)
              and spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", len(value)))
        if ok:
            for index, child in enumerate(value):
                _check(f"{path}[{index}]", spec["items"], child)
    elif kind == "string":
        ok = isinstance(value, str) and bool(value)
    elif kind == "boolean":
        ok = isinstance(value, bool)
    else:
        types = int if kind == "integer" else (int, float)
        ok = isinstance(value, types) and not isinstance(value, bool)
        if ok:
            try:
                ok = math.isfinite(value)
            except OverflowError:  # an integer beyond float64
                ok = False
    if ok and "enum" in spec:
        ok = value in spec["enum"]
    if ok and "minimum" in spec:
        ok = value >= spec["minimum"]
    if ok and "maximum" in spec:
        ok = value <= spec["maximum"]
    if ok and "exclusiveMinimum" in spec:
        ok = value > spec["exclusiveMinimum"]
    if not ok:
        raise ProviderError("BAD_ARGUMENTS", f"{path}: invalid value {str(value)[:80]!r}", path)


def _page(rows: list, arguments: Mapping[str, Any]) -> dict:
    limit, offset = arguments.get("limit", 50), arguments.get("offset", 0)
    return {"total": len(rows), "offset": offset, "limit": limit, "items": rows[offset:offset + limit]}


_POINT_KEYS = ("branch", "heel_rad", "trim_rad", "origin_z_m", "mass_kg", "gz_m", "righting_moment_Nm",
               "generalized_Qheel_Nm", "vertical_residual_N", "trim_residual_Nm")


def _summarise(result: Any, arguments: Mapping[str, Any]) -> dict:
    from .workflow import stability_metrics

    data = result.to_dict()
    points = sorted(data["points"], key=lambda point: point["heel_rad"])
    work = data["work"]
    # Openings are one per study opening, in two places: page both.
    metrics, equilibrium = stability_metrics(result), data["equilibrium"]
    if equilibrium is not None:
        openings = equilibrium["openings"]
        equilibrium = {**equilibrium, "openings": _page(openings, arguments),
                       "openings_immersed": sum(bool(opening["immersed"]) for opening in openings)}
    for branch in metrics["branches"].values():
        limit = branch["downflooding"]
        if limit is not None:
            branch["downflooding"] = {**limit, "openings": _page(limit["openings"], arguments)}
    return {
        "status": data["status"],
        "result_identity": result.identity,
        "study_identity": data["study_identity"],
        "assurance": data["assurance"],
        "equilibrium": equilibrium,
        "metrics": metrics,
        "points": _page([{key: point.get(key) for key in _POINT_KEYS} for point in points], arguments),
        "failures": _page(data["failures"], arguments),
        "controls": data["request"]["controls"],
        "owner_queries": work["attempted_owner_queries"],
    }


class _Session:
    def __init__(self, context: Mapping[str, Any]) -> None:
        self._context = context
        self._results: dict[str, tuple[str, Any]] = {}  # identity -> (operation, result), latest last

    def call(self, name: str, arguments: Mapping[str, Any]) -> dict:
        schema = next((item["input_schema"] for item in _OPERATIONS if item["name"] == name), None)
        if schema is None:
            raise ProviderError("UNKNOWN_OPERATION", f"no operation {name!r}")
        _check("$", schema, arguments)
        return getattr(self, "_" + name)(dict(arguments))

    def close(self) -> None:
        self._results.clear()

    def _held(self) -> list[dict]:
        made = []
        for identity, (operation, result) in self._results.items():
            data = result.to_dict()
            made.append({"result_identity": identity, "operation": operation, "status": data["status"],
                         "points": len(data["points"]), "failures": len(data["failures"])})
        return made

    def _capabilities(self, arguments: dict) -> dict:
        from .services import capabilities

        return capabilities()

    def _project(self, arguments: dict) -> Any:
        from .domain import (GeometrySource, LoadingCondition, MassItem, Project, VesselDefinition)
        from .persistence import read_bytes
        from .validation import canonical_bytes, decode_json

        given = [key for key in _INLINE if key in arguments]
        if "project_path" in arguments:
            if given:
                raise ProviderError("BAD_ARGUMENTS", f"give project_path or {', '.join(given)}, not both")
            file = self._context["resolve_read"](arguments["project_path"])
            return Project.from_dict(decode_json(read_bytes(file)))
        if len(given) != len(_INLINE):
            raise ProviderError("BAD_ARGUMENTS", "give project_path, or all of " + ", ".join(_INLINE))
        source = GeometrySource("reference_box_v1", canonical_bytes(dict(arguments["box"])).decode())
        items = tuple(MassItem(m["item_id"], m["mass_kg"], tuple(m["cg_body_m"]), m["source"], tuple(m["covers"]))
                      for m in arguments["masses"])
        condition = LoadingCondition("mcp-condition", "MCP condition", items,
                                     arguments["water_density_kg_m3"], arguments["gravity_m_s2"])
        return Project(VesselDefinition("mcp-reference-box", "Analytical reference box", source), condition)

    def _reference_hydrostatics(self, arguments: dict) -> dict:
        from .conventions import Pose
        from .services import analyze, analyze_integrals

        project = self._project(arguments)
        pose = Pose(origin_z_m=-float(arguments["draft_m"]))
        allow = arguments["allow_reference"]
        properties = analyze_integrals(project, pose=pose, allow_reference=allow)
        properties.pop("input")
        record = analyze(project, calculation="hydrostatics", pose=pose, allow_reference=allow).to_dict()
        return {"draft_m": float(arguments["draft_m"]), "properties": properties,
                "state": record["output"]["state"], "status": record["output"]["status"],
                "assurance": record["assurance"], "input_hash": record["input_hash"]}

    def _reference_equilibrium(self, arguments: dict) -> dict:
        from .services import analyze

        project = self._project(arguments)
        record = analyze(project, calculation="equilibrium",
                         allow_reference=arguments["allow_reference"]).to_dict()
        return {**record["output"], "settings_used": project.settings.to_dict(),
                "assurance": record["assurance"], "input_hash": record["input_hash"]}

    def _h1_query(self, arguments: dict) -> dict:
        from .conventions import Pose
        from .persistence import read_bytes
        from .providers.anygeometry_h1 import H1Query
        from .providers.h1_worker import run_job
        from .providers.protocol import HalfSpace
        from .validation import decode_json

        if arguments.get("b1", False) == ("snapshot_path" in arguments):
            raise ProviderError("BAD_ARGUMENTS", "give exactly one of snapshot_path and b1=true")
        snapshot = None
        if "snapshot_path" in arguments:
            snapshot = decode_json(read_bytes(self._context["resolve_read"](arguments["snapshot_path"])))
            # A JSON null would otherwise select the B1 fixture below.
            if not isinstance(snapshot, Mapping):
                raise ProviderError("BAD_ARGUMENTS", "the snapshot file must hold a JSON object",
                                    "$.snapshot_path")
        normal, offset = Pose(float(arguments["heel_rad"]), float(arguments["trim_rad"]),
                              -float(arguments["draft_m"])).waterplane()
        options = {key: arguments[key] for key in ("order", "rtol") if key in arguments}
        job = dict(action="query_b1" if snapshot is None else "query_snapshot",
                   allow_development=arguments["allow_development"],
                   query=H1Query(HalfSpace(normal, offset), **options).to_dict(), snapshot=snapshot)
        return run_job(job)

    def _study(self, path: str) -> tuple[Any, Any]:
        from .workflow import load_stability_study

        return load_stability_study(self._context["resolve_read"](path))

    def _run(self, arguments: dict, curve: bool) -> dict:
        from pathlib import Path

        from .workflow import calculate_gz_curve, solve_floating_equilibrium

        if curve and (arguments["mode"] == "fixed_trim") != ("fixed_trim_rad" in arguments):
            raise ProviderError("BAD_ARGUMENTS", "give fixed_trim_rad with mode fixed_trim, and only then",
                                "$.fixed_trim_rad")
        # Never seed from the saved result: the owner returns a matching one without
        # authenticating its geometry runtime.
        study = self._study(arguments["study_path"])[0]
        wheel = study.to_dict()["owner_wheel"]
        # The study names a file of its own: hold it to the same root.
        if not Path(wheel).is_absolute():
            raise ProviderError("BAD_PATH", "the study's owner_wheel must be an absolute path")
        self._context["resolve_read"](wheel)
        try:
            if curve:
                result = calculate_gz_curve(
                    study, profile=arguments["profile"], mode=arguments["mode"],
                    fixed_trim_rad=arguments.get("fixed_trim_rad"), heels_rad=arguments.get("heels_rad"))
            else:
                result = solve_floating_equilibrium(study)
        except ModuleNotFoundError as error:
            if (error.name or "").split(".")[0] not in ("numpy", "anygeometry"):
                raise
            raise ProviderError("PROVIDER_UNAVAILABLE",
                                f"optional dependency {error.name} is not installed") from error
        # A missing owner is recorded inside a "refused" result; report it as the refusal it is.
        data = result.to_dict()
        if data["equilibrium"] is None and not data["points"]:
            for failure in data["failures"]:
                error = failure["error"]
                if error["code"] == "PROVIDER_UNAVAILABLE":
                    raise ProviderError(error["code"], error["message"], details=error.get("details"))
        # Hold every run and judge none: which one is worth keeping is the caller's choice.
        self._results.pop(result.identity, None)
        self._results[result.identity] = ("gz_curve" if curve else "equilibrium", result)
        while len(self._results) > _RESULTS_HELD:
            del self._results[next(iter(self._results))]
        return _summarise(result, arguments)

    def _equilibrium(self, arguments: dict) -> dict:
        return self._run(arguments, curve=False)

    def _gz_curve(self, arguments: dict) -> dict:
        return self._run(arguments, curve=True)

    def _result(self, arguments: dict) -> dict:
        if arguments.get("list_runs"):
            if len(arguments) > 1:
                raise ProviderError("BAD_ARGUMENTS", "list_runs takes no other argument")
            return {"results_held": self._held()}
        if "study_path" in arguments:
            if "result_identity" in arguments:
                raise ProviderError("BAD_ARGUMENTS", "give study_path or result_identity, not both")
            result = self._study(arguments["study_path"])[1]
            if result is None:
                raise ProviderError("NO_RESULT", "the study file holds no result")
            return _summarise(result, arguments)
        held = self._held()
        if not held:
            raise ProviderError("NO_RESULT", "no result: run equilibrium or gz_curve, or name a study holding one")
        identity = arguments.get("result_identity", held[-1]["result_identity"])
        if identity not in self._results:
            raise ProviderError("NO_RESULT", f"that result is not held; the last {_RESULTS_HELD} runs are",
                                "$.result_identity", {"results_held": held})
        return _summarise(self._results[identity][1], arguments)


class _Provider:
    contract = 1
    domain = "stability"
    summary = "Ship stability foundations: reference box, H1 queries, engineering equilibrium and GZ (unqualified)"
    guide = _GUIDE
    operations = _OPERATIONS

    @property
    def version(self) -> str:
        from . import __version__

        return __version__

    def open(self, context: Mapping[str, Any]) -> _Session:
        return _Session(context)


def provider() -> _Provider:
    return _Provider()
