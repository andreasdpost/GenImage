# Plan: Simple frontend for scene templates

## Goal

A small Windows window for opening and editing the existing scene Markdown files,
saving them and invoking the existing CLI. The first example is
`examples\scenes\gemini-omni-video.md`.

## Technology

- Python with **Tkinter/ttk**: simple desktop UI, usually included with the Windows
  Python installation; no web server needed.
- Reuse the existing scene format and CLI. The frontend is launched via its own
  Python entry point.

## First version

1. **Open and save templates:** file dialogs for Open, Save and Save As. The scene name
   is editable. Ask about unsaved changes when closing or opening another file.
2. **Edit style and settings:** multi-line style field. Drop-downs for `media_type`,
   `model`, `aspect_ratio`, `resolution` and `output_format`; simple input fields for
   `duration`, `variants` and `first_frame`. Empty fields mean "not set" and get the
   existing CLI defaults. The model selection shows the image and video models already
   supported; invalid combinations are reported by the existing validation.
3. **Edit prompts:** per prompt a title field, a multi-line text field and an "active"
   checkbox. A **+** button adds an empty prompt. Many prompts remain reachable via a
   scroll area.
4. **Check and run:** the "Check" button runs the CLI with `--dry-run`, shows output and
   errors and incurs no costs. "Generate" only runs the CLI after a cost confirmation.
   Both commands use the saved state; if there are changes, the user is asked to save
   first. Output appears in the window without blocking it during the run. A second run
   cannot be started at the same time.

## Disabled prompts

The current format has no checkbox, and the parser strips HTML comments before
processing. Therefore, extend the format deliberately:

```markdown
# Prompt: Do not generate yet
<!-- genimage:disabled -->
The prompt is kept and can be re-enabled later.
```

- The marker directly after the prompt heading means "disabled"; without the marker a
  prompt is active. The UI writes or removes the marker when saving.
- Parser and planner must detect the marker **before** comments are stripped and skip
  disabled prompts in both the dry run and the real run. This way the checkbox also
  applies when calling the CLI directly.
- The original position is kept for numbering and output file names. Disabling an
  earlier prompt therefore does not change the file names of the remaining prompts, and
  resuming stays reliable.
- If all prompts are disabled, no run is started; a clear message is shown instead. The
  format and the change are documented.

## Protecting existing files

- Preserve content not edited in the form, especially `## References`, comments and
  per-prompt settings, when opening and saving; no silent conversion through the lossy
  `Scene` model. If a file cannot be edited safely, report it clearly and do not
  overwrite it.
- With "Save As", relative reference paths must still point to the same files; adjust
  paths relative to the new location.
- Before saving, warn about missing prompt titles or texts and invalid settings. Report
  file errors and the CLI exit code visibly.
- Invoke the CLI without a shell using the current Python interpreter via
  `python -m genimage.cli`; pass file paths as separate arguments. `KIE_API_KEY` remains
  an environment variable as before and is stored neither in the template nor in the
  window.

## Implementation and testing

1. Add the disable marker to parser and planner; leave existing CLI usage and files
   without the marker unchanged.
2. Implement loading and saving while preserving unedited content, then connect the
   Tkinter window and the CLI buttons.
3. Add automated tests for reading/saving, disabled and exclusively disabled prompts,
   stable numbering, references, prompt overrides, comments and "Save As". Test the dry
   run and real run with test doubles, without API calls or costs.
4. On Windows, manually open the Gemini example and a scene with multiple prompts, edit,
   save, reopen and check via dry run.

**Later, not for the first version:** graphical reference image editor, reordering
prompts via drag and drop, preview of generated media and further convenience features.
