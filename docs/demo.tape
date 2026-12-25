# VHS tape for recording PromptStudio CLI demo GIF (`vhs docs/demo.tape`)
Output docs/assets/cli-demo.gif

Set Shell "pwsh"
Set FontSize 15
Set Width 1100
Set Height 640
Set Padding 20
Set Theme "Catppuccin Mocha"

Type "cd promptstudio"
Enter
Sleep 500ms

Type "$env:PROMPTSTUDIO_ENABLE_FAKE_PROVIDER='true'"
Enter
Sleep 400ms

Type ".venv\Scripts\promptstudio.exe optimize --prompt 'Hi please kindly classify {{message}} cleanly!' --provider fake"
Enter
Sleep 3s

Type ".venv\Scripts\promptstudio.exe seed"
Enter
Sleep 2s
