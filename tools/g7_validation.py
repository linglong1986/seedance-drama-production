"""Cross-field validation for the versioned G7 review contract."""

from __future__ import annotations

import math
import json
import re
from pathlib import Path

if __package__:
    from .direct_dialogue import HEADING
else:
    from direct_dialogue import HEADING


_COVERAGE = json.loads((Path(__file__).resolve().parents[1] / "schemas/g7_coverage.json").read_text(encoding="utf-8"))
DOMAIN_IDS = tuple(_COVERAGE["domain_ids"])
SHOT_DOMAIN_IDS = tuple(_COVERAGE["shot_domain_ids"])
EXTERNAL_GATE_IDS = tuple(_COVERAGE["external_gate_ids"])
DOMAIN_RULE_IDS = {row["id"]: set(row["rule_ids"]) for row in _COVERAGE["domains"]}
RESPONSE_VERSION = _COVERAGE["response_version"]
RESPONSE_COVERAGE_VERSION = _COVERAGE["coverage_version"]
RECEIPT_VERSION = _COVERAGE["receipt_version"]
STATUSES = {"PASS", "FAIL", "REVIEW_REQUIRED", "OPEN", "N/A"}
DECISIONS = {"PASS", "FAIL", "REVIEW_REQUIRED"}
SEVERITIES = {"ERROR", "REVIEW_REQUIRED", "NOTE"}
SECTIONS = {
    "场景内容", "参考素材", "空间布局", "首帧与站位", "镜头组织", "光学与景别",
    "摄影机", "动作与对白时间轴", "角色表演任务", "物理", "光线", "声音",
    "成像基调", "输出设置", "正向锁定", "__GLOBAL__",
}
RESPONSE_KEYS = {
    "response_version", "coverage_version", "rule_bindings", "ruleset_sha256", "decision", "quality_summary",
    "coverage", "shot_checks", "external_gates", "findings",
}
DOMAIN_CHECK_KEYS = {"domain_id", "status", "rule_refs", "evidence_refs", "rationale"}
SHOT_CHECK_KEYS = {"shot_id", "time_window_s", "checks"}
FINDING_KEYS = {
    "issue_id", "severity", "domain_ids", "clip_id", "revision", "shot_id", "time_window_s",
    "section", "candidate_locator", "candidate_excerpt", "rule_refs", "source_refs", "message",
    "minimum_fix_target", "allowed_scope", "related_impact", "regression_checks", "review_level", "status",
}


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


EVIDENCE_ID = re.compile(r"[\w-]+")
_LOCATOR_RE = re.compile(r"^(?P<id>" + EVIDENCE_ID.pattern + r")#L(?P<start>[1-9][0-9]*)(?:-L(?P<end>[1-9][0-9]*))?$")
_RANK = {"N/A": 0, "PASS": 1, "OPEN": 2, "REVIEW_REQUIRED": 3, "FAIL": 4}
_ALWAYS_APPLICABLE = {"G7-01", "G7-02", "G7-05", "G7-11"}
_GATE_EVIDENCE_REQUIREMENTS = _COVERAGE["external_gate_evidence_requirements"]


def _gate_evidence_satisfied(gate_id: str, kinds: set[str]) -> bool:
    return set(_GATE_EVIDENCE_REQUIREMENTS[gate_id]) <= kinds


def _validate_rule_refs(rule_refs, rule_ids, rule_catalog, where: str, require_locators=False) -> None:
    _require(isinstance(rule_refs, list) and bool(rule_refs), f"{where}_rule_refs_required")
    _require(all(isinstance(reference, str) for reference in rule_refs), f"{where}_invalid_rule_ref")
    _require(len(rule_refs) == len(set(rule_refs)), f"{where}_duplicate_rule_refs")
    for reference in rule_refs:
        match = _LOCATOR_RE.fullmatch(reference) if "#" in reference else None
        identifier = match.group("id") if match else reference
        _require(identifier in rule_ids, f"{where}_unknown_rule_ref:{reference}")
        if require_locators:
            _require(match is not None, f"{where}_rule_locator_required:{reference}")
        if match:
            start = int(match.group("start"))
            end = int(match.group("end") or start)
            line_count = rule_catalog[identifier].get("line_count")
            _require(type(line_count) is int and 1 <= start <= end <= line_count,
                     f"{where}_rule_locator_out_of_range:{reference}")
            allowed = rule_catalog[identifier].get("allowed_line_range")
            if allowed:
                _require(allowed[0] <= start <= end <= allowed[1],
                         f"{where}_rule_locator_outside_bound_range:{reference}")


def _validate_evidence_refs(evidence_refs, evidence_catalog, where: str) -> None:
    _require(isinstance(evidence_refs, list), f"{where}_invalid_evidence_refs")
    _require(all(isinstance(reference, str) for reference in evidence_refs), f"{where}_invalid_evidence_ref")
    _require(len(evidence_refs) == len(set(evidence_refs)), f"{where}_duplicate_evidence_refs")
    for reference in evidence_refs:
        match = _LOCATOR_RE.fullmatch(reference) if "#" in reference else None
        identifier = match.group("id") if match else reference
        _require(identifier in evidence_catalog, f"{where}_unresolved_evidence_ref:{reference}")
        if match:
            start = int(match.group("start"))
            end = int(match.group("end") or start)
            line_count = evidence_catalog[identifier].get("line_count")
            _require(type(line_count) is int and 1 <= start <= end <= line_count,
                     f"{where}_evidence_locator_out_of_range:{reference}")
            allowed = evidence_catalog[identifier].get("allowed_line_range")
            if allowed:
                _require(allowed[0] <= start <= end <= allowed[1],
                         f"{where}_evidence_locator_outside_bound_range:{reference}")
        else:
            _require(evidence_catalog[identifier].get("kind") in {"image", "video", "audio", "binary"},
                     f"{where}_evidence_locator_required:{reference}")


def _validate_refs(rule_refs, evidence_refs, rule_ids, rule_catalog, evidence_catalog, where: str,
                   require_rule_locators=False) -> None:
    _validate_rule_refs(rule_refs, rule_ids, rule_catalog, where, require_rule_locators)
    _validate_evidence_refs(evidence_refs, evidence_catalog, where)


def _validate_domain_check(value, expected_id, rule_ids, rule_catalog, evidence_catalog, where: str) -> str:
    _require(isinstance(value, dict) and set(value) == DOMAIN_CHECK_KEYS, f"{where}_shape")
    _require(value["domain_id"] == expected_id, f"{where}_domain_id_mismatch")
    _require(isinstance(value["status"], str) and value["status"] in STATUSES, f"{where}_invalid_status")
    _require(_is_text(value["rationale"]), f"{where}_rationale_required")
    _validate_refs(value["rule_refs"], value["evidence_refs"], rule_ids, rule_catalog,
                   evidence_catalog, where, require_rule_locators=True)
    required_rules = DOMAIN_RULE_IDS[expected_id]
    referenced_rules = {reference.split("#", 1)[0] for reference in value["rule_refs"]}
    _require(required_rules <= referenced_rules, f"{where}_required_rule_refs_missing")
    if value["status"] == "PASS":
        _require(bool(value["evidence_refs"]), f"{where}_pass_without_evidence")
        if expected_id != "G7-12":
            evidence_kinds = {evidence_catalog[reference.split("#", 1)[0]]["kind"]
                              for reference in value["evidence_refs"]}
            _require("candidate" in evidence_kinds,
                     f"{where}_pass_without_candidate_evidence")
            _require("source" in evidence_kinds,
                     f"{where}_pass_without_source_evidence")
    if value["status"] == "FAIL":
        _require(bool(value["evidence_refs"]), f"{where}_fail_without_evidence")
    if value["status"] == "N/A":
        _require(len(value["rationale"].strip()) >= 12, f"{where}_na_without_reason")
    return value["status"]


def _normalize_evidence_catalog(value) -> dict[str, dict]:
    if isinstance(value, list):
        rows = value
    elif isinstance(value, dict):
        rows = list(value.values())
    else:
        raise ValueError("g7_evidence_catalog_invalid")
    catalog = {}
    for row in rows:
        _require(isinstance(row, dict), "g7_evidence_catalog_row_invalid")
        identifier = row.get("id")
        _require(_is_text(identifier) and EVIDENCE_ID.fullmatch(identifier) and identifier not in catalog,
                 "g7_evidence_catalog_duplicate_or_missing_id")
        _require(_is_text(row.get("kind")) and _is_text(row.get("path")),
                 f"g7_evidence_catalog_identity_invalid:{identifier}")
        _require(isinstance(row.get("sha256"), str)
                 and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) is not None,
                 f"g7_evidence_catalog_hash_invalid:{identifier}")
        line_count = row.get("line_count")
        if line_count is not None:
            _require(type(line_count) is int and line_count >= 1,
                     f"g7_evidence_catalog_line_count_invalid:{identifier}")
        allowed = row.get("allowed_line_range")
        if allowed is not None:
            _require(isinstance(allowed, list) and len(allowed) == 2
                     and all(type(point) is int for point in allowed)
                     and line_count is not None and 1 <= allowed[0] <= allowed[1] <= line_count,
                     f"g7_evidence_catalog_line_range_invalid:{identifier}")
        catalog[identifier] = row
    return catalog


def _valid_time_window(value) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(point) in (int, float) and math.isfinite(point) for point in value)
        and 0 <= value[0] < value[1]
    )


def validate_g7_response(
    value: dict,
    *,
    expected_shots: list[dict],
    clip_id: str,
    revision: str,
    candidate_text: str,
    expected_rule_bindings: list[dict],
    expected_ruleset_sha256: str,
    evidence_catalog,
) -> None:
    """Reject incomplete or contradictory G7 model responses before registration."""
    _require(isinstance(value, dict) and set(value) == RESPONSE_KEYS, "g7_response_shape")
    _require(value["response_version"] == RESPONSE_VERSION, "g7_response_version_mismatch")
    _require(value["coverage_version"] == RESPONSE_COVERAGE_VERSION, "g7_coverage_version_mismatch")
    _require(value["decision"] in DECISIONS, "invalid_g7_decision")
    _require(_is_text(value["quality_summary"]), "g7_quality_summary_required")
    _require(value["rule_bindings"] == expected_rule_bindings, "g7_rule_binding_mismatch")
    _require(value["ruleset_sha256"] == expected_ruleset_sha256, "g7_ruleset_sha256_mismatch")

    evidence_catalog = _normalize_evidence_catalog(evidence_catalog)

    rule_ids = {item["id"] for item in expected_rule_bindings}
    _require(len(rule_ids) == len(expected_rule_bindings), "duplicate_bound_rule_id")
    rule_catalog = {item["id"]: evidence_catalog.get("RULE-" + item["id"], {})
                    for item in expected_rule_bindings}
    _require(all(item.get("line_count") for item in rule_catalog.values()), "bound_rule_line_count_missing")

    coverage = value["coverage"]
    _require(isinstance(coverage, list) and len(coverage) == len(DOMAIN_IDS), "g7_coverage_count")
    coverage_by_id = {}
    for item in coverage:
        _require(isinstance(item, dict) and item.get("domain_id") in DOMAIN_IDS, "g7_coverage_domain_invalid")
        domain_id = item["domain_id"]
        _require(domain_id not in coverage_by_id, f"g7_duplicate_coverage_domain:{domain_id}")
        coverage_by_id[domain_id] = _validate_domain_check(
            item, domain_id, rule_ids, rule_catalog, evidence_catalog, f"coverage_{domain_id}"
        )
    _require(set(coverage_by_id) == set(DOMAIN_IDS), "g7_coverage_missing_domain")

    _require(isinstance(expected_shots, list) and bool(expected_shots), "g7_expected_shots_missing")
    shot_checks = value["shot_checks"]
    _require(isinstance(shot_checks, list) and len(shot_checks) == len(expected_shots), "g7_shot_check_count")
    expected_by_id = {str(item["id"]): item["time"] for item in expected_shots}
    _require(len(expected_by_id) == len(expected_shots), "g7_expected_shot_ids_not_unique")
    observed_shots = {}
    shot_statuses = []
    for shot in shot_checks:
        _require(isinstance(shot, dict) and set(shot) == SHOT_CHECK_KEYS, "g7_shot_check_shape")
        shot_id = shot["shot_id"]
        _require(isinstance(shot_id, str) and shot_id in expected_by_id, f"g7_unknown_shot:{shot_id}")
        _require(shot_id not in observed_shots, f"g7_duplicate_shot:{shot_id}")
        window = shot["time_window_s"]
        _require(_valid_time_window(window), f"g7_invalid_shot_time:{shot_id}")
        expected_window = expected_by_id[shot_id]
        _require(window == expected_window, f"g7_shot_time_mismatch:{shot_id}")
        checks = shot["checks"]
        _require(isinstance(checks, list) and len(checks) == len(SHOT_DOMAIN_IDS),
                 f"g7_shot_domain_count:{shot_id}")
        domain_map = {}
        for check in checks:
            _require(isinstance(check, dict) and check.get("domain_id") in SHOT_DOMAIN_IDS,
                     f"g7_shot_domain_invalid:{shot_id}")
            domain_id = check["domain_id"]
            _require(domain_id not in domain_map, f"g7_duplicate_shot_domain:{shot_id}:{domain_id}")
            domain_map[domain_id] = _validate_domain_check(
                check, domain_id, rule_ids, rule_catalog, evidence_catalog,
                f"shot_{shot_id}_{domain_id}"
            )
        _require(set(domain_map) == set(SHOT_DOMAIN_IDS), f"g7_shot_domain_missing:{shot_id}")
        shot_statuses.extend(domain_map.values())
        observed_shots[shot_id] = domain_map
    _require(set(observed_shots) == set(expected_by_id), "g7_shot_coverage_mismatch")
    for domain_id in SHOT_DOMAIN_IDS:
        shot_statuses_for_domain = [checks[domain_id] for checks in observed_shots.values()]
        aggregate_status = coverage_by_id[domain_id]
        required_rank = max(_RANK[status] for status in shot_statuses_for_domain)
        if all(status == "N/A" for status in shot_statuses_for_domain):
            _require(aggregate_status == "N/A", f"g7_domain_aggregate_mismatch:{domain_id}")
        else:
            _require(_RANK[aggregate_status] >= required_rank,
                     f"g7_domain_aggregate_mismatch:{domain_id}")
        if domain_id in _ALWAYS_APPLICABLE:
            _require(aggregate_status != "N/A", f"g7_required_domain_na:{domain_id}")

    gates = value["external_gates"]
    _require(isinstance(gates, list) and len(gates) == len(EXTERNAL_GATE_IDS), "g7_external_gate_count")
    gate_by_id = validate_external_gates(gates, evidence_catalog)
    _require(set(gate_by_id) == set(EXTERNAL_GATE_IDS), "g7_external_gate_missing")

    external_aggregate = coverage_by_id["G7-12"]
    gate_values = set(gate_by_id.values())
    if "FAIL" in gate_values:
        _require(external_aggregate == "FAIL", "g7_external_aggregate_mismatch")
    elif "REVIEW_REQUIRED" in gate_values:
        _require(external_aggregate == "REVIEW_REQUIRED", "g7_external_aggregate_mismatch")
    elif "OPEN" in gate_values:
        _require(external_aggregate == "OPEN", "g7_external_aggregate_mismatch")
    elif gate_values == {"N/A"}:
        _require(external_aggregate == "N/A", "g7_external_aggregate_mismatch")
    else:
        _require(external_aggregate == "PASS", "g7_external_aggregate_mismatch")

    findings = value["findings"]
    severities, failures = validate_findings(findings, clip_id, revision, candidate_text, expected_by_id,
                                             rule_catalog, evidence_catalog)

    failed_checks = {(shot_id, domain_id) for shot_id, checks in observed_shots.items()
                     for domain_id, status in checks.items() if status == "FAIL"}
    failed_domains = {domain_id for domain_id, status in coverage_by_id.items() if status == "FAIL"}
    failed_gates = {gate_id for gate_id, status in gate_by_id.items() if status == "FAIL"}
    for shot_id, domain_id in failed_checks:
        _require(any(finding["severity"] == "ERROR" and domain_id in finding["domain_ids"]
                     and finding["shot_id"] == shot_id for finding in findings),
                 f"g7_failed_shot_without_issue:{shot_id}:{domain_id}")
    for domain_id in failed_domains:
        _require(any(finding["severity"] == "ERROR" and domain_id in finding["domain_ids"]
                     for finding in findings), f"g7_failed_domain_without_issue:{domain_id}")
    for gate_id in failed_gates:
        _require(any(finding["severity"] == "ERROR" and "G7-12" in finding["domain_ids"]
                     for finding in findings), f"g7_failed_gate_without_issue:{gate_id}")
    for finding in failures:
        # A failure on a different shot cannot justify an ERROR on a passing shot.
        if finding["section"] == "__GLOBAL__":
            linked_failure = any(domain in failed_domains for domain in finding["domain_ids"])
        else:
            linked_failure = any((finding["shot_id"], domain) in failed_checks for domain in finding["domain_ids"])
            linked_failure = linked_failure or ("G7-12" in finding["domain_ids"] and bool(failed_gates))
        _require(linked_failure, f"g7_error_without_failed_check:{finding['issue_id']}")

    covered_statuses = [coverage_by_id[domain_id] for domain_id in SHOT_DOMAIN_IDS]
    covered_statuses.extend(shot_statuses)
    if "FAIL" in covered_statuses or "FAIL" in gate_values or "ERROR" in severities:
        expected_decision = "FAIL"
    elif (any(status in {"REVIEW_REQUIRED", "OPEN"} for status in covered_statuses)
          or "REVIEW_REQUIRED" in gate_values or "REVIEW_REQUIRED" in severities):
        expected_decision = "REVIEW_REQUIRED"
    else:
        expected_decision = "PASS"
    _require(value["decision"] == expected_decision, "g7_decision_coverage_mismatch")


def validate_external_gates(gates, evidence_catalog):
    gate_by_id = {}
    for gate in gates:
        _require(isinstance(gate, dict) and set(gate) == {
            "gate_id", "status", "evidence_refs", "rationale", "required_evidence"
        }, "g7_external_gate_shape")
        gate_id = gate["gate_id"]
        _require(gate_id in EXTERNAL_GATE_IDS, f"g7_unknown_external_gate:{gate_id}")
        _require(gate_id not in gate_by_id, f"g7_duplicate_external_gate:{gate_id}")
        _require(isinstance(gate["status"], str) and gate["status"] in STATUSES,
                 f"g7_invalid_external_gate_status:{gate_id}")
        _require(_is_text(gate["rationale"]), f"g7_external_gate_rationale_required:{gate_id}")
        expected_evidence = _GATE_EVIDENCE_REQUIREMENTS[gate_id]
        _require(gate["required_evidence"] == expected_evidence,
                 f"g7_external_gate_required_evidence_invalid:{gate_id}")
        _validate_evidence_refs(gate["evidence_refs"], evidence_catalog, f"external_gate_{gate_id}")
        if gate["status"] in {"PASS", "FAIL"}:
            _require(bool(gate["evidence_refs"]), f"g7_external_gate_{gate['status'].lower()}_without_evidence:{gate_id}")
        if gate["status"] == "PASS":
            kinds = {evidence_catalog[reference.split("#", 1)[0]]["kind"]
                     for reference in gate["evidence_refs"]}
            _require(_gate_evidence_satisfied(gate_id, kinds),
                     f"g7_external_gate_pass_without_required_evidence:{gate_id}")
        if gate["status"] == "N/A":
            _require(len(gate["rationale"].strip()) >= 12, f"g7_external_gate_na_without_reason:{gate_id}")
        gate_by_id[gate_id] = gate["status"]
    return gate_by_id


def validate_findings(findings, clip_id, revision, candidate_text, expected_by_id, rule_catalog, evidence_catalog):
    rule_ids = set(rule_catalog)
    _require(isinstance(findings, list), "g7_findings_invalid")
    issue_ids = set()
    severities = set()
    failures = []
    candidate_lines = candidate_text.splitlines()
    sections = []
    section = None
    for line in candidate_lines:
        if heading := HEADING.match(line):
            section = "参考素材" if heading[1] == "当前参考素材" else heading[1]
        sections.append(section)
    for item in findings:
        _require(isinstance(item, dict) and set(item) == FINDING_KEYS, "g7_finding_shape")
        issue_id = item["issue_id"]
        _require(isinstance(issue_id, str) and re.fullmatch(r"G7-I-[A-Za-z0-9_-]{1,24}", issue_id),
                 "g7_finding_issue_id_invalid")
        _require(issue_id not in issue_ids, f"g7_duplicate_issue_id:{issue_id}")
        issue_ids.add(issue_id)
        _require(item["severity"] in SEVERITIES, f"g7_finding_severity_invalid:{issue_id}")
        severities.add(item["severity"])
        domains = item["domain_ids"]
        _require(isinstance(domains, list) and bool(domains)
                 and all(isinstance(domain, str) for domain in domains)
                 and len(domains) == len(set(domains))
                 and set(domains) <= set(DOMAIN_IDS), f"g7_finding_domains_invalid:{issue_id}")
        _require(item["clip_id"] == clip_id and item["revision"] == revision,
                 f"g7_finding_clip_binding_mismatch:{issue_id}")
        _require(item["section"] in SECTIONS, f"g7_finding_section_invalid:{issue_id}")
        locator = item["candidate_locator"]
        location_match = re.fullmatch(r"L([1-9][0-9]*)(?:-L([1-9][0-9]*))?", locator) if isinstance(locator, str) else None
        _require(location_match is not None, f"g7_finding_locator_invalid:{issue_id}")
        excerpt = item["candidate_excerpt"]
        _require(_is_text(excerpt) and excerpt in candidate_text, f"g7_finding_excerpt_unresolved:{issue_id}")
        location_start = int(location_match.group(1))
        location_end = int(location_match.group(2) or location_start)
        _require(location_start <= location_end <= len(candidate_lines), f"g7_finding_locator_out_of_range:{issue_id}")
        hits = [i for i in range(location_start - 1, location_end) if excerpt in candidate_lines[i]]
        _require(hits, f"g7_finding_locator_excerpt_mismatch:{issue_id}")
        if item["section"] != "__GLOBAL__":
            _require(any(sections[i] == item["section"] for i in hits),
                     f"g7_finding_section_unresolved:{issue_id}")
            _require(isinstance(item["shot_id"], str) and item["shot_id"] in expected_by_id,
                     f"g7_finding_shot_unresolved:{issue_id}")
            window = item["time_window_s"]
            _require(_valid_time_window(window), f"g7_finding_time_invalid:{issue_id}")
            shot_start, shot_end = expected_by_id[item["shot_id"]]
            _require(shot_start <= window[0] and window[1] <= shot_end,
                     f"g7_finding_time_outside_shot:{issue_id}")
        else:
            _require(item["shot_id"] is None and item["time_window_s"] is None,
                     f"g7_global_finding_location_invalid:{issue_id}")
        _validate_refs(item["rule_refs"], item["source_refs"], rule_ids, rule_catalog,
                       evidence_catalog, f"finding_{issue_id}", require_rule_locators=True)
        for field in ("message", "minimum_fix_target", "allowed_scope"):
            _require(_is_text(item[field]), f"g7_finding_{field}_missing:{issue_id}")
        for field in ("related_impact", "regression_checks"):
            _require(isinstance(item[field], list) and bool(item[field])
                     and all(_is_text(value) for value in item[field]),
                     f"g7_finding_{field}_missing:{issue_id}")
        _require(item["review_level"] in {"MECHANICAL", "SCOPED_G7", "FULL_G7"},
                 f"g7_finding_review_level_invalid:{issue_id}")
        _require(item["status"] == "OPEN", f"g7_finding_must_remain_open:{issue_id}")
        if item["severity"] == "ERROR":
            failures.append(item)
    return severities, failures


def validate_scoped_response(response, context, clip, revision, text):
    """Check cited evidence and outstanding failures, without asserting full coverage."""
    catalog = _normalize_evidence_catalog(context["evidence_catalog"])
    rules = {row["id"]: catalog.get("RULE-" + row["id"], {}) for row in context["rule_bindings"]}
    shots = {str(shot["id"]): shot["time"] for shot in context["shots"]}
    gates = validate_external_gates(response["external_gates"], catalog)
    _, failures = validate_findings(response["findings"], clip, revision, text, shots, rules, catalog)
    if "FAIL" in gates.values():
        _require(any("G7-12" in item["domain_ids"] for item in failures), "scoped_failed_gate_without_issue")
    for check in response["issue_checks"]:
        issue = check["issue_id"]
        _validate_evidence_refs(check["evidence_refs"], catalog, "scoped_" + issue)
        if check["decision"] == "PASS":
            _require(not any(f["issue_id"] in (issue, check.get("finding_id")) for f in failures),
                     "scoped_pass_conflicts_with_error:" + issue)
        if check["decision"] == "FAIL":
            # Informal issue keys can be outside the finding schema's G7-I-... namespace.
            target = check.get("finding_id", issue)
            _require(any(f["issue_id"] == target for f in failures), "scoped_failed_check_without_issue:" + issue)
