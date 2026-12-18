# Voice Companion launch checklist

Status as of October 21, 2026 (version 0.2.160-test in progress). Items marked **Will**
need you or an account only you control; everything else Claude can do in
pull requests. Update this file as items are finished.

## Must do before launch

### New GitHub account and Cloudflare R2 updates (November 7, 2026)
- Done: the project moved to `giantpos0-oss/Voice-Companion-Updates`.
  Updates come from Cloudflare R2 at updates.voicecompanionapp.com, not GitHub
  releases. The source repository can be private whenever Will wants: publishing
  no longer needs a public repository.
- Done: the eSpeak source moves into the bucket (`third-party/`) on the first
  build, with the same checksum check.
- [ ] **Every tester (0.2.209):** install 0.2.209 by hand once, from the
      [newest installer](https://updates.voicecompanionapp.com/VoiceCompanion-Setup.exe).
      Copies on 0.2.208 or older still read the old GitHub feed and will not find it.
      Then say "What version?" and check settings, email accounts and documents.
- [ ] **Will:** set up Chrome Web Store publishing on the new account
      (`tools/chrome-store-publishing.md`). Until then the store step skips itself.
- [ ] **Will:** point the Chrome Web Store privacy policy link at the copy in this
      repository, or at a page on voicecompanionapp.com.

### Privacy of the beta and the code
- Superseded November 7, 2026 (see above): the releases-only repository
  `willwalsh14-hub/voice-companion-releases` is retired.
- Decision (Will, November 2, 2026): the source code becomes private.
- Done (November 3): the releases repository exists, `RELEASES_TOKEN` is set,
  and it has the bug report forms, the privacy policy and a README.
- Done (November 3): the privacy policy contact is willwalsh14@gmail.com.
- [ ] Confirm a release reached the releases repository (Claude).
- [ ] **Will:** in the Chrome Web Store dashboard, set the extension's privacy
      policy link to the copy in the releases repository. The copy here
      disappears when this repository goes private.
- [ ] Tell testers to report bugs on the releases repository's issues page.
      Issues there are public: no passwords, email contents or personal details.
- Decision (Will, November 4, 2026): **stay public for now.** Private builds would cost
  about $90 to $100 a month at the current pace (about 100 Windows build minutes a
  release, about 100 releases a month; GitHub Free includes $12, about 1,200 Windows
  minutes). Revisit closer to launch, when releases slow down, or with a self-hosted
  runner on a spare Windows PC (free).
- [ ] **Will, later:** make this repository private. Before that, every copy must be on
      0.2.200 or newer (ask testers to say "What version?"). Then remove the fallback
      feed from `update-settings.json` in the next release.

### Trust and installation
- [ ] **Code-sign the installer and app (Will: buy a code-signing certificate, e.g. an OV or EV certificate or Azure Trusted Signing).**
  Without it, Windows SmartScreen warns on every install, and updates are
  trusted only through GitHub (the installer's SHA-256 comes from the same
  release). Claude then adds signing to the build and an Authenticode
  check to `app_updates.py` and `apply-update.ps1` before an update runs.
- [ ] Test the installer on a clean Windows 11 PC that has never had the
      build tools (the build guide's "Before giving it to the veteran" steps),
      with NVDA and with JAWS running, to check that speech does not clash.

- [ ] **Will or a tester (update close step, 0.2.172):** with Chrome, Edge
      and Thunderbird open and the user guide open in Word, accept an update.
      Check that you hear that Word is using a Voice Companion file, that
      Chrome, Edge and Thunderbird stay open, and that the update installs
      and Voice Companion starts again once Word is closed. The 0.2.171 update
      failed on Will's PC because Setup could not close VoiceCompanion.exe and
      four browser host processes; `close-companion.ps1` now closes them first.

### Accounts and store reviews (Will)
- [x] **Gmail and Outlook verification:** no longer needed. Will decided on
      October 26, 2026 that email works only through Thunderbird and Yahoo.
      The direct Gmail and Microsoft sign-in, Google Contacts sync and their
      app registrations were removed (branch `claude/email-thunderbird-only`).
      Saved Gmail and Microsoft accounts are removed at startup, said once.
      Will can delete the `GOOGLE_CLIENT_JSON` repository secret, and the
      Google and Microsoft app registrations, after that release is out.
- [ ] **Will or a tester (Thunderbird-only email):** on a PC that had a
      direct Gmail account, start the new version once. Check that it says
      the Gmail account was removed, then selects the Thunderbird account,
      and that saved email drafts still open and send from it.
- [x] **Browser extension:** approved and live on the Chrome Web Store
      (version 0.4.0, October 17, 2026).
- [x] **Will:** upload extension 0.4.1 (shipped in app 0.2.152-test) to the
      Chrome Web Store. Submitted for review October 21, 2026. From 0.2.153 embedded Edge is the default browser and
      does not need the extension; the extension stays for people who want
      their own Chrome or Edge, and for sites that need Google sign-in.
- [ ] **Will or a tester:** try Thunderbird email on a real PC: install
      Thunderbird, add the email account, install "Voice Companion Mail
      Connection.xpi" from the app folder (EMAIL SETUP - Helper, section 3),
      then in Companion say Add account and choose Thunderbird. Check reading,
      replying, sending, moving and deleting.
- [ ] **Will or a tester:** on a PC without WebView2 problems, check that web
      pages open in embedded Edge by default and that NVDA or JAWS do not
      fight Companion's speech in that window.
- [ ] **Will (Thunderbird 154 and newer, branch `claude/thunderbird-154`):** on
      his own PC with Thunderbird ESR and working accounts, use email once and say
      yes to the update question (or say "Update Thunderbird"). Check that every
      account still opens and sends without a new sign-in, then add the Microsoft
      365 address with "Add Thunderbird account" and check that it says "It will
      connect with Microsoft Graph". The update itself passed on a Windows runner
      with real Thunderbird ESR 153.6 to Release 159 (try PR 82). A real Graph
      sign-in, saved passwords and the Graph choice page could not be checked there.
- [ ] Review `PRIVACY-POLICY.md` against what the app actually sends
      (OpenAI narration when the AI voice is on, Yahoo mail servers,
      station and podcast directories, GitHub for updates).

- [ ] **Will or a tester (0.2.158):** try on a real PC:
      Thunderbird setup with Thunderbird closed (say yes to install and start);
      "Set up Chrome" with an existing Chrome and with a fresh install (does the
      Enable extension prompt get focus and get read?); YouTube in embedded Edge
      (speed, Skip ad, app mode with K/J/L, seek and volume sliders); Alt in
      the email inbox and in a draft.

- [ ] **Will or a tester (0.2.160):** on a real PC:
  - F12 once and twice, and Insert+F12; Control+F12 sleeps and wakes.
  - Browser sound gets quieter while Companion speaks (embedded Edge and Chrome), each ducking level, and NVDA is never lowered.
  - Add Thunderbird account with Thunderbird 153 or newer: Continue comes on after the address is filled in; Gmail sign-in opens in embedded Edge and in Chrome.
  - Back on a few sites; app mode with Control+Shift+Space on YouTube (K, J, L, sliders) feels instant.
  - Arrow and Tab into text boxes on sites Will uses; tell Claude any site where typing does not go in.
- [ ] Num Lock read as Alt (key_state.py, branch claude/numlock-alt): the Windows trial showed real Alt key presses sent by the test did not arrive as expected. Investigate before releasing.

- [ ] Window freeze in Windows release tests (0.2.158 to 0.2.160): a new window sometimes never ran its first update (thread inside Tk mainloop, 'checks done': 0). From 0.2.160 the real-window key tests run in their own process after the other release tests (real_window_tests.py). If they still freeze there, the window itself can freeze and must be fixed before launch. Leads: main-thread COM (test_file_manager Dispatch), windows left by failed tests, cross-thread activation messages.
- [ ] Alt opened the Windows system menu (Will, Oct 23): Tk's Windows Alt bindings on "all" outrank Companion's. Fix on claude/alt-windows (PR #47 trial); it likely also explains the Num Lock trial failures (PR #40, #45).

### Reliability work (Claude)
- [ ] Split command handling in `companion.py` into smaller parts with an
      explicit priority order, without changing behaviour. Safety net in place:
      `tools/routing_snapshot.py` records 4,067 phrase-and-screen results. First
      piece moved: the email inbox screen (`handle_mailbox_screen`). Next: the
      web, document and email-draft screens, then a priority table for the
      early checks in `_handle`.
- [ ] Widen the routing snapshot to more screen states (an open email message,
      a web page with a list or form field focused, a pending send review,
      media playing). Paths not reached by the snapshot are not yet protected.
- [ ] Reduce shared global state in `companion.py` so tests and features do
      not leak into each other.
- [x] Write all settings files atomically (`speech-settings.json`,
      `email-list-size.txt`, `browser-choice.txt`). Done in the routing
      safety-net pull request; ships with the next release.
- [ ] Replace hand-made test fakes with real library behaviour where it
      matters (mail providers, file system, browser).
- [ ] Add an opt-in "Send problem report" command that saves a short,
      private diagnostic file (version, last commands, error) that a tester
      can attach to a bug report. No document or email contents.

### YouTube screen (branch claude/youtube-player, not released yet)
- [ ] **Will or a tester, on the real youtube.com:** the page reader was built
      and tested on saved pages shaped like youtube.com, because the live site
      cannot be reached from the build machine. Check on a real PC, signed out
      in embedded Edge and signed in with Chrome: Home, search with a filter
      (This week, Only channels), a channel, Watch later, History, playing a
      video, K, J, L, C and R (captions), Q (quality), N (next video), ads
      (said, and Skip offered when allowed), T, U and W (each asks first), and
      reading comments. If a list says "YouTube changed its page", note which
      list; the reader then needs the new page shape added (youtube_page.py).
- [ ] **Will:** Google may refuse sign-in in guided Chrome too, because a
      program controls it ("This browser or app may not be secure"). If it
      does, sign in with your own Chrome and the extension instead; tell Claude
      so the spoken offer can say that first.

## Should do before launch

Problems found in the October 2026 review. All fixed in 0.2.153-test, with tests:
- [x] A manual "check for updates" leaves a flag set, so a later automatic
      update offer can interrupt any screen, including document editing.
- [x] HTML email with an unclosed `<head>` reads as blank.
- [x] Two email drafts whose titles differ only in punctuation share one file.
- [x] Opening a Gmail list of 1,000 messages makes about 1,000 separate
      requests (slow, can hit Google's rate limit).
- [x] Google Contacts sync stops completely if one contact fails.
- [x] One malformed scheduled radio recording repeats an error every 10 seconds.
- [x] The update helper does not restart the app if the old copy is still
      running after 30 seconds.
- [x] Speech and media message queues can raise an error if their worker
      thread has stopped. (Only the update window's queue could; fixed.)
- [x] Listing or cancelling a damaged scheduled recording stopped the app.

## Later
- [x] Main builds for 0.2.154 and 0.2.155 each failed once and passed on rerun
      (logs unreadable). The 0.2.156 pull request failed the same step, and
      the new build annotations showed a race in test_native_settings: it typed
      into the previous Options dialog before the next one was drawn. Fixed;
      most likely the same cause. If a main build fails again, read the
      annotations.
- [x] test_skip_ad_in_a_shadow_root failed on some runs and passed on others,
      on main too. Cause: the page made its Skip button with a 300 ms timer,
      which raced the first page reading on a busy computer. When the timer
      won, the button was already known and no news was said. The test now
      shows the button only after the page is read.
- [x] test_a_stalled_main_loop_writes_a_freeze_report_once failed once in a
      full Linux run (October 29, 2026) and passed alone. Cause: the freeze
      report was written in two steps, and on a busy computer the test read it
      before the thread stacks were in it. The report is now written whole,
      then put in place, so it is never seen half written.
- [ ] Known and kept by design: in Dictation only mode, a sentence starting
      with "find" still runs the editor's find command.
- [ ] A volunteer tester group beyond the private beta, with a short weekly
      check-in script.

## How bugs get fixed now
1. A tester or Will opens an issue on the releases repository ("Something went wrong" form), or
   tells Claude in one sentence.
2. Claude reproduces it, adds a failing test, fixes it, runs
   `tools/run_checks.py --compare main`, and opens a pull request.
3. The three GitHub checks must pass, including the Windows build.
4. Will says go; Claude bumps the version, writes release notes, merges,
   and confirms the release is live.

## 0.2.172: Thunderbird add-on check failed once, then passed (found October 28, 2026)
- quitChecks waited a fixed 5 ms for the dispatched quit. Windows timers are about 15 ms, so the wait could end first.
- The test now waits for the quit itself, up to 2 seconds.

## 0.2.172: next station after a broken one failed to start on Windows (October 28, 2026)
- test_consumer_audio: after a station that failed, the next one said it could not start.
- Likely cause: the failed stream's emptying load() interrupts the next play() with an AbortError.
- The player now tries an interrupted start again, and records why a start failed (last_start_error), so a failure names its reason.
## 0.2.173: real window tests crashed with Tcl_AsyncDelete on Windows (October 28, 2026)
- The new hint line widget was kept as self.hint_label and never released at close, so another thread freed it.
- Fixed by releasing it on the window thread. test_window_widget_release now checks that every widget kept on the window is released.

## 0.2.174: Thunderbird stand-in tests passed on a try branch but failed in the build (October 29, 2026)
- The stand-in was a copy of sys.executable named thunderbird.exe. In the build, sys.executable is a virtual environment's python.exe, which only launches the real Python as another program, so the windows belonged to python.exe.
- Fixed by copying sys._base_executable. Lesson: a try branch must run tests the way the build does (same Python, same order).

## 0.2.176: Thunderbird add-on check failed on Windows (October 29, 2026)
- The account setup test cleared the form with a fixed 40 ms timer, which raced the fill on a slow Windows runner.
- The test now clears the form after the open call returns.
## Thunderbird add account test failed only on a busy computer (found October 29, 2026)
- experimentChecks, the Thunderbird 158 form reset case, failed when the computer was busy and passed alone.
- Cause: Account Hub can clear its form during the add-on's last short wait. The add-on then answered "not filled in", and Voice Companion told the person to type the address. A real defect, not only a test problem.
- Fixed by filling the form again before answering. A new test makes the reset happen during that wait every time.

## Thunderbird 159 on a real Windows runner (October 29, 2026, try PR 82)
- Windows PowerShell started from PowerShell 7 cannot load Get-AuthenticodeSignature (inherited PSModulePath). Mozilla's and Google's installers were refused with no reason. Both checks now drop PSModulePath and name their reason.
- Thunderbird lists a Microsoft Graph account to add-ons as type "extension:graph" (prefs.js says "graph"). The fakes now use the real type.
- GitHub keeps only 10 notices and 10 warnings per step, and job logs cannot be read from Claude's session. Try workflows report results in grouped annotations.

## Podcast player without a window (October 29, 2026, branch claude/podcast-feedback)
- The radio and podcast player's Firefox now runs headless, so no window takes the keyboard.
- On Windows (try branch, PR 86) it showed no window, kept the focus, and played forward, three runs out of three.
- [ ] Build computers have no sound device. A person must listen once to confirm the sound reaches the speakers. If it does not, start Firefox with a window again, minimized and off the taskbar.

## 0.2.185: update close test failed in the main build after passing on the pull request (October 30, 2026)
- Cause: `test-update-close-windows.ps1` read the close log with `Get-Content` while the close step was still appending to it. Windows refused the read ("being used by another process"), and the error ended the test.
- Fix: `Read-Shared` opens the log with read and write sharing. A busy file counts as "not ready yet", and the wait goes on.
- 0.2.185 was merged but not published. 0.2.186 carries its changes.

## 0.2.190: the unsaved-changes web test said to fail sometimes (October 31, 2026)
- The sweep log said `LiveDialogTests.test_unsaved_changes_keep_the_page_and_a_second_try_leaves` failed on main sometimes.
- It passed 45 times out of 45 here: 12 runs alone, 8 runs of its module, and 25 dirty-page tries in one process. Leaving took about 0.2 seconds, far below the 4-second limit.
- No failure output was kept, so the cause is not known yet.
- [x] If it fails again, keep the full failure text (the message it got and the time it took) and add it here before rerunning.
- Found November 6, 2026 (nightly sweep). Twelve copies at once failed about 1 run in 12. The step record said: "open an address with changes" stayed open as it should, then "open it again" took 0.00 seconds and said "The page did not open. Check the address and internet connection."
- Cause: right after the browser stops a page change because of unsaved changes, Chromium can stop the next page change at once with net::ERR_ABORTED, without asking the page again. The first stop reaches it late. It happened most after Back, when the page came from the browser's page cache. Plain Playwright showed it too, with no Companion code.
- Fix: `BrowserBackend.goto` tries once more when that stop comes within a minute of a page staying open, and the page did not just ask again. 56 runs of LiveDialogTests at once then all passed. Unit tests: `test_web_keyboard_only.SecondTryToLeaveTests`.

## 0.2.190: a note was not saved when a command left it (October 31, 2026)
- Found while checking routing: "Media menu" said in a note opened the Media menu, and the note was not saved. Starting a new note then lost its words.
- Fix: any command that leaves a note saves it first (`NOTE_KEPT_OPEN` in companion.py lists the screens that come back to it). If it cannot be saved, the note stays open.

## 0.2.214: a syntax error in one test file hid the whole Linux test run (November 16, 2026)

- A missing bracket in `test_file_manager_tags.py` stopped the main test group before any test ran.
- `tools/run_checks.py` found no failure lines, so it said "No new failures." twice. The Windows trial caught it.
- Fix: when a test group prints no "Ran N tests" line, `run_checks.py` now counts it as a failure and names the error.
- Checked by breaking the file on purpose: the run then reports "TESTS DID NOT RUN ... SyntaxError".
- The full run then found three real failures (File manager Picture items had no keys). Those are fixed: Control+Shift+D describes the picture, Control+Shift+K asks about it.

## 0.2.215: freeze report test failed only in the full run (found November 18, 2026)

- Cause: freeze watchers were numbered with a counter in FREEZE_WATCH. Tests that use
  `mock.patch.dict(FREEZE_WATCH, ...)` put the counter back when they end, so an old watcher could get
  its number back. A watcher also checked whether it had been replaced only before sleeping, so a
  replaced watcher could wake, see the newer test's freeze, and mark it reported in its own folder.
- Fix: each watcher has its own token (`object()`), and it checks again right after sleeping.
  `test_a_replaced_watcher_does_nothing_after_it_wakes` fails without the fix.
- Also: `tools/run_checks.py` now runs the Thunderbird add-on and browser extension node tests. An
  add-on test was found only by the Windows build, an hour later.

## 0.2.217: Chrome held back clicks while Companion covered it (November 18, 2026)

- What Will heard: "loading page" and "the page did not load cleanly" after clicking a link in his own Chrome.
- Cause: Companion's window covers Chrome. Chrome then treats its own window as hidden and holds back mouse input. Reading the page still worked, so it looked like a broken site.
- Why it was missed: every sweep and live test ran Chrome in front. None ran Chrome behind Companion.
- Fix: `page_act` in `web_assistant.py`. A click or key gets 1.5 seconds; then it is done through the page, once, and written to browser-log.txt. If the page already moved, it is not done again. Links, buttons, tick boxes, radio buttons, list options, combo boxes and YouTube buttons all use it.
- Kept from now on: the web sweep's held mode (`tools/web_sweep.py --held`) and `test_held_back_input.py`.
- [ ] **Will:** his Chrome runs a store copy of the extension older than 0.4.3. It cannot update. Replace it (guide chapter 18, "Replace an old extension") or finish store publishing.

## 0.2.226: the close step can kill its own console and stop writing (found December 18, 2026)

- `test_update_close.test_real_processes_and_locked_files_on_windows` failed once on the 0.2.226 release branch, then passed on the next run. It was not caused by that release: that workflow does not build the app and nothing in 0.2.226 touches the close step.
- What the log shows: the close step reached "All Voice Companion programs are closed" and then wrote nothing for the 60 seconds the test waits for "All Voice Companion files are free".
- Cause: `close-companion.ps1` line 23 counts `conhost.exe` and `powershell.exe` as helpers to close when the app started them. When the app starts the update, the close step is itself a PowerShell child of the app. It spares itself and its ancestors, but not the `conhost.exe` serving its own console, because the app started that too. It kills the console its own output goes through, and the next write can hang. Whether it hangs is a race, which is why a rerun passes.
- Why this matters beyond the test: an update started from inside the app is the normal path. If this happens on a user's computer, the update stops after everything is closed, with no speech and no log.
- Not fixed yet. The fix is to spare the console host attached to the close step itself, the same way the step spares itself and its ancestors. It is Windows-only behaviour, so it needs a `claude/try-` branch and a real Windows run before it joins a release.
- [ ] **Decision for Will:** whether to fix this before the next release.
