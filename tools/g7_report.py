"""Check external responses against their frozen episode, without running a reviewer."""
import hashlib
import json
from pathlib import Path

from g7_validation import validate_g7_response, validate_scoped_response


def check_schema(archive, report, scoped):
    # Only resolve our local schema pair. Never fetch references supplied in a ZIP.
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    schema_dir = Path(__file__).resolve().parents[1] / "schemas"
    name = "g7_scoped_response.schema.json" if scoped else "g7_episode_response.schema.json"
    schemas = {}
    for file in (name, "g7_response.schema.json"):
        local = json.loads((schema_dir / file).read_bytes())
        bundled = json.loads(archive.read("schemas/" + file))
        # Legacy copies label the same 1.3 response contract as 1.2 in the title.
        if file == "g7_response.schema.json" and bundled.get("title") == "G7 full-coverage model response v1.2":
            bundled["title"] = local["title"]
        if bundled != local:
            raise ValueError(f"review schema differs from this installation: {file}")
        schemas[file] = local
    registry = Registry().with_resource("g7_response.schema.json",
                                       Resource.from_contents(schemas["g7_response.schema.json"]))
    validator = Draft202012Validator(schemas[name], registry=registry)
    error = next(validator.iter_errors(report), None)
    if error:
        raise ValueError(f"invalid G7 response at {error.json_path}: {error.message}")


def check_rules(archive, report, members):
    manifest = json.loads(archive.read("references/G7_RULE_BINDINGS.json"))
    bindings = report["rule_bindings"]
    if [row["id"] for row in bindings] != manifest["required_rule_ids"] or len(bindings) != len(manifest["rules"]):
        raise ValueError("review rule selection mismatch")
    for row, expected in zip(bindings, manifest["rules"]):
        if (any(row[k] != expected[k] for k in ("id", "version", "path", "sha256"))
                or members.get(row["path"]) != row["sha256"]):
            raise ValueError("review rule binding mismatch")
    digest = hashlib.sha256(json.dumps(bindings, ensure_ascii=False, sort_keys=True,
                                        separators=(",", ":")).encode()).hexdigest()
    if digest != report["ruleset_sha256"]:
        raise ValueError("review ruleset hash mismatch")


def review_contexts(archive, members, candidates, index, scoped):
    """Run the same evidence and scope checks before publication and on report import."""
    from g7_media import verify_archive_media
    from g7_validation import _normalize_evidence_catalog

    by_key = {(row["clip_id"], row["revision"]): row for row in index.get("clips", [])}
    member_digests = set(members.values())
    contexts = {}
    full_ruleset = None
    if scoped and not by_key:
        raise ValueError("scoped review requires an episode index")
    for key, (path, text) in candidates.items():
        clip, revision = key
        if not text.strip():
            raise ValueError(f"empty frozen candidate: {key}")
        context_path = f"依据/{clip}/{revision}/review_context.json"
        ctx = None
        if context_path in members:
            ctx = json.loads(archive.read(context_path))
            # Revised DIRECT catalogs use archive paths. Older runs record local source paths.
            if (ctx["candidate_sha256"] != members[path]
                    or any(m["sha256"] not in member_digests for m in ctx["evidence_catalog"])
                    or (ctx.get("archive_paths") and any(members.get(m["path"]) != m["sha256"]
                                                        for m in ctx["evidence_catalog"]))
                    or not any(m["id"] == "CANDIDATE-FINAL" and m["sha256"] == members[path]
                               for m in ctx["evidence_catalog"])):
                raise ValueError(f"unbound review evidence: {key}")
        elif by_key.get(key, {}).get("review_context_required"):
            raise ValueError(f"missing review context: {key}")
        if ctx is None:
            if scoped:
                raise ValueError(f"scoped report requires same-version review context: {key}")
            continue
        if not ctx.get("shots"):
            raise ValueError(f"missing review shots: {key}")
        check_rules(archive, ctx, members)
        if not scoped and full_ruleset not in (None, ctx["ruleset_sha256"]):
            raise ValueError("inconsistent episode rule bindings; export a uniform FULL_G7 ruleset")
        full_ruleset = ctx["ruleset_sha256"]
        _normalize_evidence_catalog(ctx["evidence_catalog"])
        verify_archive_media(archive, members, ctx["evidence_catalog"])
        contexts[key] = ctx
    return contexts


def validate_report(archive, report, members, candidates, index):
    """Distinguish informal findings, checked envelopes and full DIRECT evidence checks."""
    if not isinstance(report, dict):
        raise ValueError("expected a JSON report object")
    if "reviews" not in report:
        if ("response_version" in report or "decision" in report or "review_scope" in report
                or not isinstance(report.get("findings"), list) or not report["findings"]):
            raise ValueError("provide episode reviews or a nonempty informal findings list")
        return "INFORMAL_FINDINGS"

    scope = index.get("review_scope", "SCOPED_G7" if "schemas/g7_scoped_response.schema.json" in members else "FULL_G7")
    if scope not in ("SCOPED_G7", "FULL_G7"):
        raise ValueError("unknown review scope")
    scoped = scope == "SCOPED_G7"
    if scoped and ("decision" in report or "response_version" in report):
        raise ValueError("scoped reviews cannot declare full coverage")
    check_schema(archive, report, scoped)
    if not scoped:
        check_rules(archive, report, members)
    submitted = [(r["clip_id"], r["revision"]) for r in report["reviews"]]
    if len(submitted) != len(set(submitted)) or set(submitted) != set(candidates):
        raise ValueError("reviews must cover each frozen Clip/revision exactly once")
    by_key = {(row["clip_id"], row["revision"]): row for row in index.get("clips", [])}
    decisions = set()
    contexts = review_contexts(archive, members, candidates, index, scoped)
    checked = 0
    for row in report["reviews"]:
        clip, revision = key = row["clip_id"], row["revision"]
        path, text = candidates[key]
        if row["candidate_sha256"] != members[path]:
            raise ValueError(f"report binding mismatch: {key}")
        response = row["response"]
        for finding in response["findings"]:
            if (finding["clip_id"], finding["revision"]) != key:
                raise ValueError(f"finding binding mismatch: {key}")
        ctx = contexts.get(key)
        if scoped:
            ids = [item["issue_id"] for item in response["issue_checks"]]
            expected = by_key.get(key, {}).get("issue_ids")
            if len(ids) != len(set(ids)) or (expected is not None and set(ids) != set(expected)):
                raise ValueError(f"scoped issue coverage mismatch: {key}")
            validate_scoped_response(response, ctx, clip, revision, text)
            continue

        decisions.add(response["decision"])
        if any(response[k] != report[k] for k in ("rule_bindings", "ruleset_sha256", "coverage_version")):
            raise ValueError(f"inconsistent episode and Clip rule bindings: {key}")
        if ctx is not None:
            validate_g7_response(response, expected_shots=ctx["shots"], clip_id=clip, revision=revision,
                                 candidate_text=text, expected_rule_bindings=ctx["rule_bindings"],
                                 expected_ruleset_sha256=ctx["ruleset_sha256"],
                                 evidence_catalog=ctx["evidence_catalog"])
            checked += 1
    if scoped:
        return "SCOPED_SCHEMA_AND_BINDINGS"
    decision = next(d for d in ("FAIL", "REVIEW_REQUIRED", "PASS") if d in decisions)
    if report["decision"] != decision:
        raise ValueError("episode decision conflicts with Clip decisions")
    return "FULL_CROSS_CHECKED" if checked == len(candidates) else "SCHEMA_AND_BINDINGS_ONLY"
