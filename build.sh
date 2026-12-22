#!/bin/zsh --no-rcs
# Packages the workflow. The files are listed by name so that prefs.plist, which
# holds the user's access token, can never end up in the package.
set -euo pipefail
cd "${0:a:h}"
package=Lunatask-workflow.alfredworkflow
rm -f "$package"
zip -q "$package" info.plist icon.png lunatask.py form.alfredui/ui.json LICENSE
unzip -l "$package"
