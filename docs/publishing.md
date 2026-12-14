# Publishing a Heusk version (beginner guide)

Everything is done on the GitHub website. No terminal.

## One-time setup: the signing key

Heusk only installs an update if it carries a valid signature. The signature
is made automatically by GitHub with a private key that you store, once, as a
secret in the repository.

1. Open the file `HEUSK_SIGNING_KEY.txt` that Claude sent you. It contains one line of text.
2. Go to https://github.com/fatalnero7-bit/heusk → **Settings** (top bar of the repository) →
   **Secrets and variables** → **Actions** → **New repository secret**.
3. Name: `HEUSK_SIGNING_KEY`. Secret: paste the line. Click **Add secret**.
4. Keep a copy of the file somewhere safe (e.g. a USB key), then delete it from Downloads.
   Never share it: anyone with this key could sign a fake Heusk update.
   If it is lost, Claude can make a new key; already installed copies then need a manual reinstall once.

## Publishing a version

Normally nothing to do: when Claude merges a new version number into `main`, GitHub publishes the
release automatically and installed copies update themselves. The manual steps below are only a fallback.

## Rebuilding the WoW vocabulary

Actions tab → **Build Heusk** → **Run workflow** → tick **Rebuild the WoW vocabulary** → **Run workflow**.
About 15 minutes later a new version is published and Heusk updates itself.

## Manual publishing (fallback)

1. On the repository page, click **Releases** (right column) → **Draft a new release**.
2. **Choose a tag** → type the version, e.g. `v0.2.0` (always `v` + three numbers, higher than the last one) → **Create new tag**.
3. Title: the same text. Description: a short note of what changed.
4. Leave "Set as a pre-release" **unticked**, then **Publish release**.
5. Open the **Actions** tab: the "Build Heusk" run builds, tests, signs and attaches the files
   (about 10 minutes). When it shows a green tick, the release contains:
   - `Heusk-Setup-0.2.0.exe`: the installer.
   - `Heusk-0.2.0-update.zip` and `.sig`: used by installed copies to update themselves.
   - `HeuskFocusTest.exe`: the focus test tool.

If the run is red, open it and send Claude the error shown.

Installed copies find the new version at their next startup check (or Settings → Updates → Check now),
then restart into it when Heusk is idle.
