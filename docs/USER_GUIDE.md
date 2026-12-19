# Using Room AC Control

Launch from the **Room AC Control** shortcut that the installer adds to the Start menu (and to the desktop, if you left that ticked), or with **Start Room AC Control.cmd** in the portable folder. Sign in using the hOn email/password account that already controls the AC on your phone. Turn on the **Remember me on this computer** switch, below the password, for encrypted automatic sign-in after the first successful login. If sign-in fails, the reason appears inside the sign-in card.

Remember me is off by default. Enabling it saves your actual email and password using Windows encryption; other programs running as your Windows user can decrypt them. Existing remembered accounts retain their previous choice. Your password is passed to pyhOn for authentication; if that sign-in fails, the app signs in the way the current hOn app does.

To choose the sign-in yourself, open **Settings › Sign-in**, also available before you sign in. With **Use hOn's new sign-in** off, the app tries hOn's older sign-in first; turn it on to go straight to the one the current hOn app uses. The choice is saved, also after signing out, and applies the next time you sign in or start the app; it does not interrupt the current connection. The app never changes it: if the older sign-in fails, it connects with the new one and tells you, and tries the older one first again at the next start. With the new one on, the older one is only tried if the new one cannot be reached.

If hOn says it is limiting sign-ins, wait 15 minutes before trying again. If hOn refuses a password that you know is correct, sign in once in the hOn phone app, which may ask you to change it.

During manual or automatic sign-in, a rotating loading ring appears while your account connects and AC settings load. The form returns if sign-in fails, so you can retry. Closing the application stops the animation.

## Choose a language

The interface starts in your Windows display language: English or Portuguese (Portugal). Other system languages use English as the fallback. Click **Settings** in the window header; its panel opens over the dashboard. Choose **System language**, **English**, or **Português (Portugal)** under **Language**. The choice takes effect immediately and is saved for later launches, including after signing out.

Changing language keeps your signed-in account, pending settings and open preset drafts. Account room names and model identifiers stay as supplied by hOn. Search accepts English and Portuguese labels, with or without accents. Portuguese shows decimal temperatures with a comma; command values sent to the service retain their original format. Unrecognized cloud labels remain in their original language.

## Choose light or dark

Click **Settings** in the main window header and choose **Follow Windows**, **Light mode** or **Dark mode** under **Appearance**. Follow Windows uses the app mode set in Windows Settings › Personalization › Colors and switches within a couple of seconds when you change it there. The choice applies immediately to every open window, keeps pending settings and drafts, and is saved for later launches.

## Select an AC

The room card shows the active AC's name and model. Accounts with several units have a **Switch** button: choose a room tile to load its status. A single unit displays its connection status directly. Room names come from your cloud account.

## Readings

Below the unit picture, one row shows the **Room** temperature, **Outside** temperature, **Humidity** and **Air quality**. The AC's own sensors come first: the outdoor unit's temperature, indoor humidity and the AC's air quality level (Good, Medium or Poor). A value your AC does not measure comes from the weather at the location saved with the AC in hOn, the same forecast the hOn app shows under **Outdoor**; a small cloud beside the label marks it. Weather air quality has five levels: Good, Fair, Moderate, Poor and Very poor. Units without a temperature or humidity sensor report 0, so a reading of exactly 0 is never shown as a measurement. A unit without an air sensor reports air quality level 0; when no weather is available, it shows as Good, as in hOn, which is not a measurement. A reading neither source has shows —. The outdoor sensor sits on the outdoor unit and can read warmer than the weather while the compressor runs in the sun.

When outside weather is available, select **Outside**, **Humidity** or **Air quality** to open **Outside**: the current temperature with the forecast's low and high, humidity, chance of rain, air quality, UV index, wind and air pressure. If the AC also reports its outdoor unit's temperature, the sheet shows it below for comparison. The weather is loaded at most every 15 minutes. If the AC has no location in hOn, these values stay —.

Select **Room** (marked with a small chart) to see the room temperature over the last **24 hours** or **7 days**, with the lowest, average and highest values, the outside temperature when known, and shading for the times the AC was on. hOn does not keep this history, so the app saves one reading every ten minutes while it is open, including while it waits in the notification area. Readings older than seven days are dropped. They are encrypted for your Windows user in `%LOCALAPPDATA%\RoomACControl\history.dpapi` and never leave this computer. The line has a gap where the app was closed.

The same sheet's **Energy** tab shows the energy use the AC reports to hOn, as in the hOn app's **Energy consumption** panel: kWh for this week, this month and this year, and a bar for each day (or each month for the year). Select a total to see its bars. Many ACs do not measure their consumption; hOn then has only zeros, and the tab says **No energy data from hOn**, as the hOn app shows an empty state. The values are loaded when you open the tab, at most every 30 minutes.

A coloured banner below the unit picture appears when the AC reports a condition, and disappears by itself when it clears:

- **AC error** (red) with the code the unit reports. The code is shown as reported; check the unit or the troubleshooting section of the hOn app for its meaning.
- **Defrosting** (blue): in Heat mode the AC pauses heating to melt ice on the outdoor unit. This is normal and ends on its own.
- **Clean the air filter** (amber): the unit's filter reminder is on.

If several apply, the most serious is shown with a count such as **+1**.

## Set comfort controls

Set the temperature on the dial: drag along the ring, click a point on it, scroll over it, use the arrow keys, or use − and +. Choose a mode in the bar below the dial. Click the Fan speed tile to step to its next speed and the Sleep tile to turn Sleep on or off. The Airflow tile opens the same airflow picker as All functions, with every louver position drawn. Buttons light up under the pointer only while the AC is on. Changes are staged until you click **Apply**, which shows how many are waiting; **Discard** drops them. With nothing staged, the row says **In sync with the AC**. Other messages appear briefly above that row. Applying changes preserves the AC's power state.

The dashboard's accent follows the selected mode: blue for Cool, amber for Heat, green for Dry, violet for Fan and teal for Auto. The dial turns grey while the AC is off. Below the number, the dial says whether the AC is running, on standby, has changes pending or is awaiting confirmation.

Airflow position icons show the louver opening progressively: Position 1 is the most closed and Position 5 is the most open. Swing uses an up/down double arrow. Only positions exposed by your unit are offered. All functions uses the same control cards and mode selector as the dashboard.

The circular power control turns the unit on or off. Turning on applies the selected mode and its remembered configuration; explicit pending values override remembered ones. Each AC and mode has its own saved settings. Cool Night and Heat Night use cooling/heating with the unit's Sleep feature: choose Cool or Heat, then turn on Sleep. Selecting a mode in the mode bar turns Sleep off when supported.

Target-temperature editors in All functions and preset forms use number wheels. Drag upward for a higher temperature or downward for a lower one; you can also scroll, click neighbouring values, or use the Up/Down keys. Home and End select the range limits. The wheel follows the AC's allowed step, including decimal steps, and stops at either end of its range. An unknown or unsupported current value stays unset until you choose one.

In the settings popup, **Set value** stages the selected temperature; **Apply changes** sends it to the AC. A preset's temperature remains a draft until you explicitly start the preset. The main dashboard keeps its temperature dial.

Animated airflow follows reported operation, with blue for cooling, amber for heating, and neutral for other modes. It stops when the unit is reported off. Pending edits do not change the animation before the AC reports its status.

## All functions

All functions has four tabs. Options are discovered from the selected AC's hOn capabilities; unavailable or unreported values are identified in the interface. Choices you make here are staged on the dashboard: **Apply** and **Discard** appear at the bottom while changes wait, and the dashboard shows the same count. All functions keeps the selected mode's colour even while the AC is off; the main window turns grey when the AC is off.

- **Settings**: a Comfort card with every mode, the fan speeds, airflow (which opens a picker that draws each louver position) and the target temperature; **Features** tiles that switch on/off settings such as Eco, Silent mode, Sleep and Buzzer (Echo); and **More settings** for anything else your AC exposes.
- **Everyday use**: up to four top presets (Cool, Cool Night, Heat and Heat Night until you pick your own with **Choose up to 4**), each with its settings (mode, temperature, fan, airflow and features) behind **Show settings**; any other presets under **More**, closed until you open it (presets that only repeat a mode from the mode bar are left out); and **Remembered per mode**, showing what each mode brings back when the AC is turned on in it.
- **Maintenance**: the air-filter reminder status and the cleaning routines your AC offers. **Start** (or **Turn on**) opens a confirmation sheet at the bottom of the window; confirm there to send the routine; the card then shows **Started**. Each card says when the routine last ran. hOn does not keep past cleaning runs, so the app records the runs it sees (started here, found in hOn's last few commands, or reported by the AC while the app is open). Select the **Last run** line to set the date of a run the app did not see, such as one before you installed it: **Today**, **Yesterday**, or a date as day/month/year. Runs more than two months ago show their date.
- **Schedules**: a week view of every timer saved in hOn, the repeating schedules with their days, mode and an on/off switch, one-time timers, and **New schedule** (see Repeating schedules).

**Silent mode** enables quieter AC operation. It was previously labelled **Quiet mode**. **Buzzer (Echo)** is the separate audible command-feedback setting, previously labelled **Voice / echo**; it is not voice-assistant control or Silent mode. Sleep remains a separate setting. These controls appear only when the selected AC exposes them as editable settings. Their selection cards explain the difference, and Search also finds these descriptions.

Use **Search** (or **Ctrl+F**) to find settings and presets across Settings, Everyday use and Maintenance. Results stay grouped by their section. Search matches names, descriptions and option names; multiple words narrow the results. **Escape** returns to the current tab, and selecting a tab also clears the search. Search pauses while a preset is open; **Back to cards** restores your results.

Scroll anywhere inside the list, including the spaces between cards. Shorter tabs and search results stay fixed at the top. The temperature wheel in a preset keeps its own wheel behaviour.

Select a preset to review it in a sheet at the bottom of the window and adjust its temperature, fan, airflow (the same louver picker as the dashboard) and features. **Save** keeps those values for next time without starting anything; **Start preset** sends them. Until you save your own, Heat starts at 24 °C and Heat Night at 24 °C with Sleep and Silent mode on. A preset may turn the AC on and replace its configuration. Maintenance routines can interrupt current operation. Saved program preferences never start cleaning or service routines automatically.

## On / off timers

**End at** sits at the bottom of the dashboard. Drag the hour or minute numbers up for later values, or down for earlier values; the wheel follows the pointer and snaps to the nearest number when released. You can also scroll, use the Up/Down keys, or click the neighbouring numbers. Click **Set** to save the next occurrence of that time, today or tomorrow, using your Windows local time zone. The chip beside the wheels says **Once**; select it to repeat instead (see below). A confirmed active timer turns the row blue with a **Stop** button; editing its time retains a separate Stop action. To turn the AC on at a time, add a schedule in **Schedules**.

Schedules are saved to **hOn's cloud service** and read back before success is displayed. You can switch the computer off after saving; the AC and router still need power and internet. This does not claim that a timer is stored physically inside the AC. A scheduled start uses the selected mode and its remembered configuration, without applying them immediately. End at schedules a future power-off. Refresh also reads one-time timers created in hOn. You can change or stop a single supported timer from either app; if it changed since the last refresh, refresh again before editing it.

Stopping one half of a paired timer preserves the other half. Maintenance routines are not exposed here. If several one-time schedules overlap or the cloud returns an unfamiliar format, the affected card becomes unavailable; delete the extra ones in **Schedules** or in hOn. A failed or timed-out request may have reached the service: refresh and check hOn before retrying. There is no automatic retry of a timer mutation.

## Repeating schedules

Select the **Once** chip on End at and choose **Every day**, **Weekdays**, **Weekend** or **Choose days…**. The chip turns blue and **Set** then saves a repeating schedule instead of a one-time timer; the row returns to Once afterwards. A schedule that turns the AC on uses the selected mode with its remembered settings.

**Schedules**, the last tab in All functions, lists every timer saved in hOn for the selected AC, including ones made in the phone app:

- Repeating schedules show their times, days and the mode and temperature they apply. Use the switch to pause or resume one without deleting it, **Edit** to change its times, days, mode or temperature, or **Delete** to remove it.
- Upcoming one-time timers are listed with their date and can be deleted.
- Monthly or other repeats created in hOn are listed as **Manage in hOn**.

**New schedule** opens the editor: tick **Turn on at**, **Turn off at** or both, choose the days, and pick the mode and temperature used when it turns on; fan, airflow and other settings follow what you last used in that mode. If another active schedule starts or ends at the same time on one of the same days, you are asked before it is saved.

Repeating schedules are written in the same format the hOn app uses (days Monday to Sunday, repeated every day or weekly) and read back before success is shown. They run in hOn's cloud with the PC off, show in the phone app, and keep the clock time they were saved with: after a daylight-saving change, edit and save them again if the time looks an hour off.

The previous PC scheduler is removed entirely, and old saved PC timers do not execute. Closing the application or signing out does not cancel cloud timers; use **Stop** explicitly. The offline preview uses fictional in-memory schedules and sends no requests. The cloud scheduling adapter was checked against hOn 2.30.7; future service changes may affect compatibility.

## Status and tray

Status updates through Cloud notifications with a check every 15 seconds as a backup. You can also use **↻** (Refresh) beside All functions. Automatic updates preserve staged edits and open preset forms. Changes from the phone or physical remote appear once the AC reports them to the cloud. Temporary connection failures retry automatically.

After an accepted settings command, **Awaiting confirmation** keeps the values you sent visible while the cloud still reports older values. These are separate from unsent changes and are not automatically resent. Matching reports confirm them; after 60 seconds without confirmation, the next successful refresh shows the reported values with a warning. The power indicator and airflow animation continue to follow reported operation.

Drag the integrated header to move the window, or use its minimize and close controls. Minimize moves the app to the Windows notification area. Double-click the tray icon or choose **Open Room AC Control** to restore. **Exit** or the window's close button quits without turning the AC off.

Right-click the tray icon for quick actions on the selected AC. The menu shows its name, room temperature and mode, then **Turn on** or **Turn off**, **Eco** (while the AC is on) and **Presets**, which lists your top presets from **Everyday use**. These send the same commands as the window: turning on uses the mode's remembered settings, and a preset starts with the values its sheet shows. Choices wait while another command is being sent. Edits staged in the window but not applied are discarded when a tray action is sent.

While the app waits in the notification area, it keeps checking the AC and shows a Windows notification when the AC reports a new error code, needs its filter cleaned, goes offline, or turns on or off. A power change is put down to the **End at** or start timer when one was due within the last few minutes; otherwise it says it happened outside the app (the remote, hOn or a schedule). Changes you just sent from the app are not announced. With the window open, the dashboard's banners show the same information instead. Turn notifications off or on in **Settings › Notifications**; the choice is saved.

The main window and All functions open at a fixed size designed for their layout, so they cannot be resized or maximized. All functions scrolls when a section has more cards than fit.

## Updates

The installed and portable app checks for a newer version shortly after it starts and then about once a day. **Settings** in the main window header shows the installed version and the update status (for example **Last checked today at 09:12**), with **Check now**, or **Update** when a new version is available; the button shows a dot when a new version is waiting, and a banner above the bottom row says which version is available, with **Update** (or × to hide it until the next version). Click the version line to open the Updates window with **What's new** and **Diagnostics**.

Nothing is installed until you click **Update**. Room AC Control then downloads the new version and checks that it is signed by this project and matches its published fingerprint. It unpacks the new version next to the current one and runs its offline checks. Only when all of that passes does the app close, swap the folders and open the new version, usually within a few seconds. If the swap fails, the previous version is put back and the app tells you on its next start. Your remembered sign-in, settings and schedules are kept because they live in your Windows profile, not in the app folder. Unapplied changes are discarded, and the app asks before discarding them.

Turn off **Check automatically** in Settings (or **Check for updates automatically** in the Updates window) to stop the daily checks; **Check now** still works. Source checkouts and the offline preview never check or install updates. A copy installed with Setup.exe or the MSI updates through the same kind of installer instead. The app downloads the new signed installer, unpacks the new version to a scratch folder without installing it, and runs its offline checks. When you click **Update**, it closes, Windows Installer replaces it in the background (this can take a minute) and it opens again. **Installed apps** in Windows Settings then shows the new version. If the installer fails, Windows Installer keeps the previous version and the app tells you on its next start. Copies updated by version 0.5.1 or earlier keep showing their first installed version in **Installed apps** until this first installer update. If the app folder is not writable (for example, a portable copy under Program Files), download the new release from GitHub instead.

## Install and uninstall

`Setup.exe` and the `.msi` install the same files as the portable ZIP, for your Windows user only and without administrator rights. The Start menu shortcut is always added. **Create a desktop shortcut** (on the first page of Setup.exe, or the **Shortcuts** page of the MSI) is ticked for a new install; when you install a newer version over an older one, it starts as you left it last time. For a silent install, add `InstallDesktopShortcut=0` to `Setup.exe /quiet`, or `INSTALLDESKTOPSHORTCUT=0` to `msiexec /i ... /qn`, to skip the desktop shortcut. Running a newer installer replaces the installed version; an older one is refused. Uninstall from **Settings › Apps › Installed apps** (**Room AC Control for hOn**): it removes the app folder, including files written by in-app updates, and its shortcuts. Your remembered sign-in and settings in `%LOCALAPPDATA%\RoomACControl` are kept; sign out first if you want them removed too.

## Sign out and privacy

**Sign out**, at the bottom of **Settings**, removes remembered credentials but retains your program preferences. Credentials and preferences are protected by Windows DPAPI in `%LOCALAPPDATA%\RoomACControl\state.dpapi`. They are separate from the application folder and are not part of a source upload or portable release.

For troubleshooting, use **Export diagnostics** on the login screen or **Diagnostics** in the Updates window (click the version line in Settings). You choose the local JSON file; no report is automatically saved or uploaded. It contains the app version and up to 100 event times, event codes and error categories from this session. It excludes credentials, account/device names, identifiers and raw cloud responses. Review it before sharing. Report vulnerabilities through the [private security form](https://github.com/LuisBadal0/room-ac-control-hon/security/advisories/new).

Login, menus, inline timer previews and status refresh do not send AC control commands. An offline preview uses fictional rooms and never loads a saved account. If a command times out, refresh and check the physical unit before retrying: cloud acceptance does not guarantee that the unit has acted.
