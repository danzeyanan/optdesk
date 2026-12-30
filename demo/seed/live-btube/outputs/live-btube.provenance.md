# Provenance live-btube
- utc: 2026-08-03T13:43:10.825453+00:00
- problem_class: tube_cut
- solve_mode: mock
- knowledge_mode: seed
- revise_count: 2
- human_required: True
- gate_schema_ok: True
- gate_validate_ok: True
- gate_r1_ok: False
- gate_r2_ok: False
- gate_claim_ok: False
- Verification: BLOCKED
- verificationState: failed
- final_candidate: outputs/.drafts/live-btube-revised.md

## Artifacts
- plan_path: `outputs/.plans/live-btube.md`
- retrieval_path: `notes/live-btube-retrieval.json`
- research_path: `notes/live-btube-research.md`
- schema_path: `outputs/live-btube-schema.json`
- solution_path: `outputs/live-btube-solution.json`
- validate_path: `outputs/live-btube-validate.json`
- explain_path: `notes/live-btube-explain.md`
- draft_path: `outputs/.drafts/live-btube-draft.md`
- cited_path: `outputs/.drafts/live-btube-cited.md`
- revised_path: `outputs/.drafts/live-btube-revised.md`
- verification_path: `outputs/.drafts/live-btube-verification.md`
- claim_ledger_path: `outputs/.drafts/live-btube-claim-ledger.json`
- claim_map_path: `outputs/.drafts/live-btube-claim-map.json`
- final_candidate_path: `outputs/.drafts/live-btube-revised.md`
- paper_path: `papers/live-btube.md`
- review_path: `outputs/live-btube-review.md`
- annotations_path: `outputs/.drafts/live-btube-annotations.json`
- provenance_path: `outputs/live-btube.provenance.md`
- figure_path: `outputs/.drafts/live-btube-figure.html`
- versions_path: `outputs/.artifacts/live-btube-versions.json`
- research_run_path: `outputs/.drafts/live-btube-research-run.json`
- lab_changelog_path: `outputs/.lab/CHANGELOG.md`

## Notes
P0/P1 paper workflow: drafts layered + cite/claim-map + claim ledger + plan ledger + research gate.
Final candidate rule (Feynman): revised > cited > draft > paper.

- claimCount: 12
- claim_summary: {'verified': 2, 'failed': 3, 'unverified': 7}
- artifact_versions: 31 deps=0
- research_run_valid: True
- paper_protocol: P0+P1+P2+P3

## T3 skeleton
- thread_id: live-btube
- bridge_attachment: before_research
- bridge_path: 
- bridge_ok: True
- bridge_skipped: True
- runs_dir: runs/live-btube
- artifact_manifest_path: runs/live-btube/artifact_hashes.json
- last_snapshot_path: runs/live-btube/stages/0050_human_stop.json
- optdesk_checkpoint_id: 
- pipeline: product
- optdesk_checkpoint_id: 1f18f414-466d-6d80-802d-62e6986fbb95
