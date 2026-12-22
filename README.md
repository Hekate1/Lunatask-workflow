# Lunatask Workflow for Alfred
### The unofficial Alfred integration for the Lunatask API

<img src="images/keyword.png" width="600" alt="Workflow actions in Alfred">

## Install
To install the workflow, download the "Lunatask-workflow.alfredworkflow" file from the [latest release](https://github.com/Hekate1/Lunatask-workflow/releases/latest) and open it in Alfred

The other files in the repository are the source code and are not required for install

### Requirements
- Alfred with the Powerpack
- Alfred 6 for anything that uses a form. On Alfred 5 you can still create tasks and notes by name and track habits
- Python 3, which comes with the Xcode command line tools (`xcode-select --install`)

## Basic Usage
Before usage, the workflow must be configured in order to use the API. Once installed, use the "Configure Workflow" button and fill in your access token and primary area of life. The rest is optional

Areas, notebooks, goals, habits and people all need an ID, which you can copy from their settings in Lunatask. Further explanation is in the workflow's about section

The workflow supports:
- Creating tasks, either with just a name or with all options
- Creating notes
- Writing journal entries
- Tracking habits
- Adding relationships and relationship notes

<img src="images/form.png" width="600" alt="Task form with all options">

<img src="images/habits.png" width="600" alt="Habit list">

### Defaults
- Alfred keyword -- lluna (lowercase L twice + "una"), can be changed in the configuration
- No default hotkeys are set but some possible values are:
  - Create task with only name -- command-L
  - Create task with all options -- shift-command-L
  - Create note -- option-L

## Troubleshooting
If something fails, a notification or the form will show the error. Usually it's either the access token or a missing ID in the configuration

If nothing shows up at all, make sure notifications are turned on for Alfred in System Settings
