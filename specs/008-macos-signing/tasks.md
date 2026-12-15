# Tasks: macOS first-run fix (feature 008)

Rules as in specs/006-release-hardening/tasks.md (tests first, one commit per task, no push).

- [x] T001 Version 0.2.1 in all declarations (FR-006).
- [x] T002 `app/ci/sign_macos.py` + tests; workflows build `--bundles app`, sign, build the dmg,
      verify the mounted dmg like a download (FR-001, FR-002, FR-003 release notes).
- [x] T003 libusb-package backend, `UsbLibraryMissing` / -32014, `engine.hello.usb`, spec
      collection on macOS/Windows, CI hello check (FR-005).
- [x] T004 Link log gets the full connect failure (FR-004).
- [x] T005 `statusText` mapping + dialog sentence, vitest first (FR-004).
- [x] T006 Docs: app/README.md, CHANGELOG, this folder (FR-003).
- [ ] T007 CI macOS run green, owner starts the 0.2.1 dmg on a Mac (root agent / owner).
