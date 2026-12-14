# Tasks: Alpha release of the desktop app (feature 005)

Rules: small commits (Conventional Commits, noreply identity, trailer); never tag or push without
the owner's explicit approval; one heavy job at a time.

- [ ] T001 (ci) `.github/workflows/app-release.yml` and `tests/test_app_release_workflow.py`
      (tags, matrix, permissions, pre-release expression, installer kinds, SHA256SUMS, no signing).
- [ ] T002 (docs) `app/README.md` "Releases" section; CLAUDE.md approval = full-auto; constitution
      1.1.1 (tags `v*` CLI, `app-v*` app); this spec folder.
- [ ] T003 (dry run) Push the branch (owner approval) and run the workflow via `workflow_dispatch`;
      all three OS jobs green, artifacts hold the expected installers; fix what fails.
- [ ] T004 (merge) Open the PR, public-repo review, pipeline green, squash merge (owner approval).
- [ ] T005 (release) Tag `app-v0.1.0-alpha.1` on master (owner approval); verify the release is a
      pre-release with every installer plus `SHA256SUMS.txt` and the notes.
- [ ] T006 (cleanup) Delete the branch and worktree, set spec status to done, note findings.
