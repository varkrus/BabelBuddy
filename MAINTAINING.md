# Maintaining BabelBuddy (for the repo owner)

## How a release works
1. Change the code if needed and upload it to the repo.
2. Go to **Releases → Draft a new release**, create a tag like `v1.0.1`, write the notes, and click **Publish release**.
3. GitHub's build robot starts automatically (**Actions** tab → *Build Windows installer*). It takes about 15–30 minutes. It:
   - copies the official Python 3.11 and installs BabelBuddy's libraries into it,
   - stamps the version number into the app,
   - builds `BabelBuddy-Setup-1.0.1.exe` with Inno Setup,
   - attaches it to your release.
4. Download the installer from the release and test it once before telling friends.

The tag decides the version: `v1.0.1` → `BabelBuddy-Setup-1.0.1.exe`.

## Test build without a release
**Actions → Build Windows installer → Run workflow.** When it finishes, the installer is under *Artifacts* at the bottom of that run's page. It isn't attached to any release.

## If the build fails
Open the failed run in the **Actions** tab, click the red step, and copy the error text. The most common causes are a library releasing a broken new version (pin it in `requirements.txt`, e.g. `piper-tts==1.3.0`) or GitHub changing its Windows machines.

## Removing the "Windows protected your PC" warning (code signing)
Windows trusts installers that are **code-signed**. Options, from most to least privacy-friendly:

| Option | Cost | Publisher name shown to users |
|---|---|---|
| **SignPath Foundation** (free signing for open-source projects) | Free, needs a public repo and their approval | "SignPath Foundation". Your name isn't shown |
| **Azure Trusted Signing** | About $10/month, identity check | Your **legal name** (or company) |
| Classic certificate (OV/EV) from a certificate authority | $100–400+/year | Your **legal name** (or company) |

For anonymity, SignPath Foundation is the one to look at. Check their current requirements on signpath.org. Every signing option ties the certificate to a verified identity somewhere, even when the public sees only the foundation's name.

## Privacy checklist before each release
- Never commit `my_voice.wav`, `settings.json`, `babelbuddy.log`, `.venv/`, `voices/` (`.gitignore` already blocks these).
- Don't paste screenshots that show `C:\Users\<your name>\...` paths.
- GitHub **Settings → Emails → Keep my email addresses private** should stay on.
