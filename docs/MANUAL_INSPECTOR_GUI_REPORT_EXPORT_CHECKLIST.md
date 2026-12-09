# Manual Inspector GUI + Report Export Validation Checklist

Use in Roblox Studio or another authorized developer-controlled environment.

## A) GUI baseline

- [ ] Exactly 3 visible tabs: **Inspector**, **Settings**, **Generator**.
- [ ] Startup is idle (no automatic scan).
- [ ] **START SCAN** button is green.
- [ ] **STOP SCAN** button is red when active.
- [ ] Window can be dragged.
- [ ] Minimize/restore works.
- [ ] RightShift visibility toggle works.

## B) Inspector output text behavior

Start a scan and confirm output panel shows all of:

- [ ] inspection startup messages
- [ ] scan progress/object counts
- [ ] runtime observation status
- [ ] queue/processing information
- [ ] report preparation progress
- [ ] report download confirmation
- [ ] saved report location
- [ ] warnings/errors
- [ ] inspection termination messages

Rendering/behavior checks:

- [ ] newline rendering is correct
- [ ] wrapping is correct
- [ ] scrolling works and remains stable
- [ ] clipping/truncation does not hide active status unexpectedly
- [ ] dynamic content sizing updates as lines grow
- [ ] updates continue while scan is running
- [ ] updates still render after minimize + restore

## C) Manual lifecycle checks

- [ ] START SCAN begins a manual inspection session.
- [ ] STOP SCAN cleanly ends session without UI lockup.
- [ ] Restarting scan after stop works repeatedly.

## D) Report export checks (without interrupting inspection)

- [ ] Report export can be triggered without forcing scan termination.
- [ ] Local report delivery succeeds when local write path is available.
- [ ] Existing fallback path works when primary local delivery is unavailable.
- [ ] Download confirmation/status text reflects actual delivery mode.
- [ ] Saved artifact location/path/URL is clearly surfaced.

## E) Safety + data handling

- [ ] Bounded queue behavior remains active.
- [ ] Evidence-loss/overflow warning surfaces when limits are hit.
- [ ] Privacy-protected output behavior remains unchanged.

## F) Pass criteria

- [ ] All A–E checks pass with no regressions.
- [ ] No reintroduction of removed tabs (Capture/Automation remain absent).
