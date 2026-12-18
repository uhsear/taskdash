# Release checklist

This checklist is for the TaskDash maintainer. It lists every step from the version bump to the check
of the public release page. Work through the steps in order, and stop at the first step that fails.

## How the release moves

The public repository `uhsear/taskdash` holds the code and the releases:

1. `_tools/export_public.py` writes the committed files to a folder. It leaves out private files
   and scans the output against the deny list. Only that folder is pushed to the repository.
2. A `v*` tag in the repository runs `release.yml`. That workflow tests, builds, signs and
   publishes the release on the repository's release page, where users download it.

Releases up to `v1.1.0` were also copied by hand to `uhsear/taskdash-releases`, which is now
removed. That copy step is gone: the release workflow publishes to the public repository itself.

## 1. Prepare the version

1. Choose the version number in PEP 440 form: `1.2.0` for a release, `1.2.0rc1` for a candidate.
2. Set `TASKDASH_VERSION` in `taskdash_common.py` to that number. A test rejects any other form.
3. Move the `[Unreleased]` entries of `CHANGELOG.md` under the new version and date them.
   `CHANGELOG.md` is the one full set of release notes. The summary in `docs/INTRODUCTION.md` links
   to it. The release body holds `.github/release-notes.md` and the `CHANGELOG.md` section of the
   version, so write that section for readers. For a candidate such as `1.2.0rc1`, still use the
   heading `## [1.2.0]`. The workflow strips the `rc` suffix and fails when that section is missing.
   Add a summary entry with the release date under **Release notes** in `docs/INTRODUCTION.md`. Open it with an **Upgrade notes** block when the
   release has upgrade steps: the schema change, the commands to run and the behaviour changes.
4. Run the full suite and fix every failure:

   ```powershell
   python -m pytest -q -p no:cacheprovider
   ```

5. Commit the changes to the main branch.

## 2. Export to the repository

1. Run the export as a check. It lists what it would write and what it excludes:

   ```powershell
   python _tools/export_public.py --out C:\Temp\taskdash-export
   ```

2. Run it again with `--apply` and an empty output folder. Add `--private-list` with the path of
   your private deny list. The script then scans the output, and a deny-list hit makes it exit 1.
3. Read the credential-pattern lines that the script prints in step 2. They are a list to review, not a gate.
4. Delete every tracked file in the clone except `.git`. Copy the output into the clone. Run
   `git status` to review the added and removed files. Then commit and push. The script never
   runs `git commit` or `git push`.

## 3. Tag and build

1. Tag the commit in the repository. For a release candidate, write the tag as `v1.2.0-rc1`.
   The workflow turns it into the version `1.2.0rc1`, and publishes a pre-release.

   ```powershell
   git tag v1.2.0
   git push origin v1.2.0
   ```

2. Wait for the `release` workflow. Its jobs are `guard`, `test`, `matrix`, `install`, `wheel`,
   `build`, `sign`, `publish` and `verify`:
   - `guard` fails unless the tagged commit is on `origin/main`. Push the commit to the main branch
     before you tag it.
   - `publish` starts only after `test`, the CI matrix, the install checks, `build` and `sign` pass.
     The install checks include the upgrade from the previous release and the rollback to it.
     `publish` creates the release as a draft, so nobody can download it yet.
   - `verify` downloads the draft files and checks them as step 1 to 3 of the next part describe.
     Only when all checks pass does it make the release public with `gh release edit --draft=false`.
   - The build also runs `pip-audit` on `requirements.lock`. A known vulnerability fails the build.
3. A tag ruleset named `protect release tags` covers every `v*` tag. It blocks deleting a tag and
   moving it. A tag that failed is never reused. Fix the cause, raise the version, and tag the new
   version. Release 1.2.3 followed the unpublished tags `v1.2.1` and `v1.2.2` in this way.
4. If the check of the tag against the package version fails, fix `TASKDASH_VERSION` on the main
   branch. Then tag a new version, as step 3 says.
5. If `verify` fails, the draft stays hidden. Read the failed step. Delete the draft release, keep
   the tag, fix the cause, and release a new version.

## 4. Verify the release

The `verify` job already runs steps 1 to 3 on the draft, before the release is public. Do them again
by hand from a clean folder, with the files you download from the release page.

1. Compare each file with `SHA256SUMS.txt`:

   ```powershell
   Get-FileHash .\taskdash-*.whl -Algorithm SHA256
   ```

2. Check the signature of the wheel and of `SHA256SUMS.txt` with their `.sigstore.json` bundles, as
   `docs/INSTALL.md` describes. Each
   command must print `OK:`.
3. Run the installer in check mode with the downloaded wheel. It must report that the SHA-256 matches
   `SHA256SUMS.txt`, and it must create nothing:

   ```powershell
   .\Install-TaskDash.ps1 -InstallDir C:\TaskDash -Wheel .\taskdash-<version>-py3-none-any.whl -TaskAccount DOMAIN\svc-taskdash
   ```

4. If any check fails, delete the release and do not announce it. The tag stays. Find the cause
   first, then release a new version.

## 5. After the release

1. Open a new `[Unreleased]` section in `CHANGELOG.md`. A test fails when the heading is missing.
2. Update the pinned SHA-256 of the gitleaks archive in `install.yml` whenever you change the gitleaks version.

## Scheduled runs

`matrix.yml` runs once a week. When a scheduled run fails, `matrix-notify.yml` opens an issue named "Weekly CI matrix
failed". GitHub disables a schedule after 60 days without activity in the repository. When the weekly
run stops, open the Actions tab, select `ci-matrix`, and choose **Enable workflow**. The command
`gh workflow enable matrix.yml` does the same.

`dependabot.yml` makes Dependabot open a pull request every week. It updates the GitHub Actions and
the pip dependencies. Each action is pinned to a commit, and Dependabot changes the commit and the
version comment together. Review and merge these pull requests before the next release.
