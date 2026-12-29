# Changelog

## 0.113.1

It carries panel app 0.117.1. Update the add-on first, then the panels.

- The 3D place: the names under the icons are on a dark ground of their own, so they read over a lit wall too, where an
  icon was moved.

## 0.113.0

It carries panel app 0.117.0. Update the add-on first, then the panels.

- A large file from the add-on's page arrives now: Home Assistant refuses a request over 16 MB, so the page sends it in
  parts, and sends again a part whose connection was cut. For the 3D place's file, and for the apps of Project > Apps.
- The 3D place, on trial in Dar Hub Beta only:
  - Its lights can be real ones. On Project > 3D place you link each drawn light to a light of Home Assistant's, and one
    switch turns the whole place from trial to real. Nothing is linked by itself, and only lights can be: no switch, lock,
    door or cover. Several drawn lights linked to one real light become one icon with one state.
  - Once real, every 10 and 11 inch panel shows the linked lights as Home Assistant says they are and controls them, with
    or without a card of them. A light that does not answer is faint with a mark, never shown as off, and one not linked
    says so. A touch and a hold do what they do on the light's card.
  - The icons are yours: drag one to a free spot and its line still points at its light, and give it another name, another
    3D picture or a Home Assistant icon, in one view or in all. One touch puts them back in their automatic places.
  - You choose which places are in the bottom strip, and their order.
  - Icons and strip are changed on the add-on's page, or on the panel itself (the pencil inside the place) by one with
    the project permission. All of it is in the project's backup, and a newer file of the same place keeps it.
  - The 3D button is on the dashboard too, beside its name.

## 0.112.0

It carries panel app 0.116.0. Update the add-on first, then the panels.

- A trial, in Dar Hub Beta only: a place in 3D on 10 and 11 inch panels, made of ready pictures. Each view is one
  night picture and one picture per light, which the panel adds up as light is, so brightness and colour change live.
- Project > 3D place takes the place's file, one zip. It is checked whole first: what is wrong with it is said in plain
  words, and the file already there stays. It is kept out of the project's backup, and no place comes with the add-on.
- Once a file is there, a 3D button shows on the Rooms page of the large panels. A touch on a part of the picture goes
  to the view that faces it, the arrow goes back, and the views are named at the bottom.
- Each light has a button and a line to it: a touch turns it on or off, a hold opens its brightness and colour. These
  lights are for show, in the panel's memory: nothing in Home Assistant is read or switched.
- The panel measures how fast it opens a view, its frames, memory and heat, and sends them to that page at a touch.

## 0.111.0

Only the add-on changed: it carries the same panel app, 0.115.2.

- A Dahua door's SIP server asks one plain thing now: at the door, is this hub the main monitor or a secondary one? The
  hub sets the sound of the calls by it. It takes the place of "If the visitor does not hear you" and its three choices.
  A secondary monitor is what was "Sound told at the answer", with which a real door was heard and heard the panel.
- What was chosen before works as it did. "As usual" shows as the main monitor, "Sound told at the answer" as a
  secondary one. "Sound sent as PCMA" is offered no more, but stays where it was chosen, as "As it was set before",
  until one of the two is chosen.
- A new server takes its place from its account: 9901#0 is the main monitor, 9901#1 and up a secondary one. The warning
  about the account shows only when the hub is set as the main monitor with an account that is not the main one's.
- The boot logo is in Dar Hub Beta only, until it is tried on more panels.

## 0.110.0

It carries panel app 0.115.2. Update the add-on first, then the panels.

- Boot logo: no more maintenance on the panel, neither to start nor after each restart. The hub opens adb on a panel
  with the full lock by itself, for the check or the work you start on its page, keeps it open through the restarts,
  and closes it when the work ends or fails. This works with the panel app you have now.
- Only one touch may still be needed: where the panel's Android does not know this hub, or has forgotten it after
  about a week without adb, it asks to allow it. With panel app 0.115.2 the question stays on the panel until it is
  answered; before, the lock hid it.
- Fixed: the maker's own logo could be lost if the power was cut while one logo of ours was being replaced by another.
  It is now never written over, wherever the power is cut.
- Fixed: when the work stops before a restart, adb on the panel is no longer left with full rights.

## 0.109.0

Only the add-on changed: it carries the same panel app, 0.115.1.

- Your logo on the panel's boot screen, in Android's place. On a panel's page, Settings, Panel, Boot logo: check the
  panel, choose Dar Panel's logo (the default) or your own picture, its size, background and turn, see how it will
  look, then put it on the panel. The panel restarts once or twice. Put the first logo back undoes it.
- It works on panels whose Android is a maker's open build, with adb open on the hub's network. Nothing is written
  before you press the button, and never by an update. The maker's own file is kept on the panel. Where the start-up
  is locked, or does not say, the hub stops before it changes anything.
- The maker's first picture, shown before Android's logo, stays as it is.
- Fixed: the check of 0.108.0 could say that the boot animation file was not found when it was there.

## 0.108.0

Only the add-on changed: it carries the same panel app, 0.115.1.

- A panel's page, Settings, Panel, has a new box, Boot logo, with a button, Check the panel. It tells whether our logo
  could take Android's place as the panel starts: this Android is open, locked, or could not be read, and why. The hub
  only reads, over adb, and changes nothing on the panel. The panel must be on the hub's network, with adb open.
  Changing the logo is not part of this version.

## 0.107.0

Only the add-on changed: it carries the same panel app, 0.115.1. Nothing changes until a choice below is made.

- A Dahua door that does not hear the panels while a Dahua monitor is its main one (#0): two things to try, in the
  door's SIP server's window, If the visitor does not hear you. "Sound told at the answer" tells the door what the
  call's sound is only when a panel answers, not while it rings. "Sound sent as PCMA" uses another sound code. Neither
  is known to help, and both were tried on a pretend door only. As usual stays the default, and the hub as #0 stays the
  setup that works. The choice is there for a Dahua door's server only, and no other device's calls change.
- The log's line on each answered door call also names its sound code. For a door that calls several monitors at once, a
  second line says for how long the panel's sound held speech, or that it was silence all through.

## 0.106.0

Only the add-on's page changed: it carries the same panel app, 0.115.1.

- The Intercom page is laid out by SIP server. Each server has its own section, at the top of the page: its name, its
  address, the hub's account on it, and whether the hub is linked to it, with the reason when it is not. Its doors,
  monitors and phones are inside it. The hub's own server is always the last section, with the panels.
- A door's card shows its way as one path: the door, its SIP server, the panels that ring and how many are ready. A
  broken link is marked where it is broken.
- A server is edited and removed from its own section, a device is added to it from there, and "Add a SIP server" is on
  the page itself. Advanced keeps the sound check, the SIP log, and which server typed numbers go through.
- A device's own window starts with its SIP server and its state, and opens that server's settings.

## 0.105.1

Carries the panel app 0.115.1. Update the add-on first, then the app.

- A Dahua door with several monitors: when another monitor answered in the same moment as the panel, the door's way of
  ending the panel's call was not understood, and the panel stayed in a call with nobody. It ends at once now, and the
  panel says "Answered on another monitor".
- A door that gives up without saying so and is pressed again rings the panels at once. They were busy with its first
  call for up to 30 seconds.
- After the intercom is turned on, or restarts, the panels are ready for a call within seconds, not up to half a minute.
- The log has one line on the sound of each answered door call: the packets sent to the door and come from it, from which
  address, and how many were lost. No recording is needed.

## 0.105.0

Carries the panel app 0.115.0. Update the add-on first, then the app.

- 3D icons: All now shows every picture for every card, its own kind's first: a light can show a device, a switch or a
  scene a light fitting, a cover any of them (lit while it is open).
- A scene can have a 3D picture as it is made or changed: Another icon opens the 3D pictures, with Home Assistant's icons
  beside them, on the panel and in Dar Hub. It shows on every card of the scene.
- New 3D pictures: a moon and a sun, in a category of their own, Scenes.
- A 3D picture chosen for a scene in its card's settings did not show on the card: it does now.
- On the panel, what an icon search finds is seen while the keyboard is open, and choosing an icon closes it.
- In Dar Hub on a phone, the icon window's Cancel was cut off and its categories left little room for the icons.

## 0.104.1

Carries the panel app 0.114.1. Update the add-on first, then the app.

- A Dahua door that calls several monitors at once is sent no ring tone any more while it rings: a door that listens to
  the first sound it gets would not hear the monitor that answers. What the call's sound and picture will be is still
  told while it rings (0.103.0), which the door needs to take the answer. Other doors hear the tone as before.
- Add a device > Dahua: the hub's account is now suggested as 9901#0, the main monitor. The other Dahua monitors take
  9901#1, 9901#2... as sub monitors, and a warning says when the hub is not #0. On the panel and in Dar Hub.
- Known limit: with a Dahua monitor as the main one (#0) and the hub as #1, the door may still not hear the panel. Dahua's
  monitors talk to each other in a protocol of their own, which the hub does not have. Give the hub #0.
- Record a door call also counts the sound: how many packets went to the door and came from it, their addresses, and when
  the first one went.

## 0.104.0

Carries the panel app 0.114.0. Update the add-on first, then the app.

- Scenes move every cover now, a garage, a gate or a door too. What still goes in no scene: the relays that open a door
  (the intercom's, a garage card's). A lock is still only ever locked.
- A scene can ask before it runs: nothing, a Yes or Cancel window, or the PIN. Chosen where the scene is made or changed,
  on the panel and in Dar Hub, for every panel. A new scene that opens a garage, a gate or a door starts with the
  window; it can be turned off.
- Any card that works a device, a group or one of Home Assistant's scenes can ask for the PIN first: card settings >
  Advanced > Ask for the PIN first, on that panel. It is the user's or the installer's PIN, there is no new one. The hub
  checks it, so the card's window, one device of the group, or another card of the same device on that panel ask too.
  The devices stay open for a minute after the last command; a scene asks each time. A stop never asks.
- With no PIN set, what asks for one does not work, and the panel says where to set it. A panel app older than 0.114.0
  says "Command rejected" for it.
- Ask before acting did nothing on a group of lights, switches or fans, and on covers: it asks now, on the card and in
  the cover's window. In a scene bar the question names the scene, not the bar.
- A light or a group of lights no longer stays shown as on after its question was answered with Cancel.
- Scene bar: a long name no longer squeezes the scene's icon away; the time it last ran gives way instead.

## 0.103.2

Carries the same panel app, 0.113.0.

- Intercom > Add a device: the cards fill the width of the window whatever their number, so a kind or a make added
  later finds its place by itself.

## 0.103.1

Carries the same panel app, 0.113.0.

- Intercom > Add a device: the cards of the first step (Door, Monitor, Phone) share the whole width of the window, with
  no empty place beside them. On a narrow window they stand one under another, and the door makes stand four, two or
  one to a row, never one alone.

## 0.103.0

Carries the panel app 0.113.0: repairs before the stable release, nothing new to learn. Update the add-on first, then
the app.

- Intercom: a door now hears its call ring, sent as sound while it rings, as Dahua doors on record need before they
  confirm an answer. Meant for a door that rings on after a panel answered. It is tried on a pretend door only, not yet
  on a real one, so it may or may not be the cause.
- Intercom > Record a door call: the next call from a door is written down from its ring to its end, and the page says
  whether the door took the answer. Download gives one file to send to support, without passwords or codes.
- An update of the add-on tries again when the internet drops (five times, over about three minutes), and if it still
  fails, the last line of its log says the package server was not reached.
- A group of covers that all stand at 50% says 50% open, not All open.
- Lights: a large card on a small panel, and a large card of a colour strip, set the level, the white tone and the
  colour on the card itself.
- One thing is counted as one (1 door, 1 panel), and Arabic counts, percents and the words for on and off are the same
  everywhere.
- A device with no name in Home Assistant is called by its id's words, and a scene keeps the last name of a device
  that is gone.
- A panel left on for months takes the card limits of an updated add-on at its next edit: it kept the old ones until
  its app was started again, so a group stopped at 12 devices instead of 200.
- The chosen page's name on the designer stays readable under the pointer.

## 0.102.0

Carries the panel app 0.112.0: scenes made on the panel or on the add-on's page. Update the add-on first, then the app.

- New scene: set the devices as you want them, tick those to keep with their values of now, then give it a name and an
  icon. Lights, covers, air conditioners, fans, switches, speakers and locks together, up to 300 devices. On a panel it
  is in edit mode (Rooms > Scenes, or Add on any page) and takes the devices permission; on the add-on's page, Scenes.
- Edit a scene: change a value, add or remove a device, take the values of now again, or set all off at once. Delete
  asks first, and its cards leave every panel. A scene another panel shows needs the project permission to change.
- Scenes are kept in the hub and go with the project's backup. Nothing is made or changed in Home Assistant; its own
  scenes show and run as before, read only.
- A tap runs a scene; Hold to run, for each scene, asks for a long press on every panel.
- A scene never opens a door: doors, gates, garages and whatever opens one are left out, and named as you choose. It
  can lock a lock, never unlock it. The hub checks this again as the scene runs.
- A device that is away or refuses stops none of the others: the card says how many did not follow, the scene's page
  which and why.
- Fixed: a scene card set to confirm first ran without asking, and the smallest one ignored Hold to run.
- Not fixed yet: a real Dahua door that rings on after a panel answered. What 0.99.1 changed has not been tried on it,
  and what 0.100.1 changed is not its cause (see there).

## 0.101.0

Carries the panel app 0.111.0: a group can hold a whole home. Update the add-on first, then the app.

- A group of lights, covers, switches, fans or sensors takes up to 200 devices (12 before). Its card looks as it
  did. Locks and speakers stay at 12: every door is named before a group unlocks.
- New group and a group's settings list the devices under their rooms: tick a device, a whole room, or all of them.
- A group is sent as one command. Each device still shows its own state once Home Assistant confirms it; an
  unavailable one is skipped, and if Home Assistant refuses because one device cannot do it, each gets its own.
- The lines under a large group's name show its share: full only when all are on.

## 0.100.1

The panel app stays 0.110.0.

- Intercom: the names the call server makes up for each call are now plain letters and digits, as most phones make
  them. This was meant for a door that rings on after a panel answered, but the door's full log has since shown that
  these names are not the cause: it left an answer with a plain one too. The cause is not known yet.

## 0.100.0

Carries the panel app 0.110.0: doors, monitors and phones are added in a few steps. Update the add-on first, then
the app. Doors, servers and devices set up before stay as they are.

- Intercom > Add a device, on the add-on's page and in a panel's Settings (never on its home page; it takes the
  project permission, and the PIN if there is one). First what it is: a door, a monitor or a phone. For a door, then
  its make: Dahua, Akuvox, Hikvision or Other SIP.
- For Dahua, Akuvox and Hikvision, type the door's address, user and password once: the add-on knows the address of
  its video and of its lock. Check asks the door for a picture and says what it found; it never opens the lock.
- A door's camera is its own, one of Home Assistant's, or a link. Its own is shown without Home Assistant, and only
  while someone looks.
- A monitor or phone gets a short number (101 and up) and each panel one (201 and up); 0 rings all panels. They call
  each other and are no doorbell in Home Assistant.
- No password goes to a panel or a log.
- The four makes were tried with pretend doors only. A Hikvision door makes calls only if it has SIP settings of its
  own; a Dahua room screen works with its own door's server only. A Home Assistant switch chosen to open a door is
  turned on and never off: its relay must do that itself.

## 0.99.1

An intercom that calls a panel and rings on after the panel answers. The panel app stays 0.109.0: only the
add-on is updated.

- A door station now gets its call's names back exactly as it wrote them. Asterisk wrote them anew: a monitor's
  account 9901#0 came back as 9901%230, and an address lost its port. A door that compares the text did not take
  the answer and rang on. Tried with a pretend Dahua door and the add-on's own Asterisk, not yet with a real one.
- The add-on's log says whether the door took the answer: "the caller confirmed the answer", or "the caller does
  not confirm the answer".
- Calls from a panel to the intercom and between panels are as before, tried the same way with sound both ways.
- Home Assistant builds the add-on a little longer this time.

## 0.99.0

Carries the panel app 0.109.0: a garage door card for devices that are apart in Home Assistant.
Update the add-on first, then the app.

- Add a card > Custom > Garage door, on the panel and in the designer. Choose what you have: one button for all,
  or open, close and stop, each a switch, a button, a script or a helper; and a door sensor if there is one.
  Nothing is created, renamed or changed in Home Assistant.
- One card shows the door's 3D picture, its state and the buttons it has, at every size. On a small card a touch
  opens a window with the buttons.
- The state comes from the sensor only. Without one, or when it does not answer, the card says the state is
  unknown and never shows the door as closed. Invert the sensor if it reads the other way round.
- Short press (on by default): the add-on turns the relay off after a second, even if the panel is cut off
  meanwhile. Two relays of one door are never on together.
- It asks before opening, closing or operating, never before stopping. Ask before acting turns this off.
- The card's icon is its own and changes no device's.
- A panel on an older app shows this card empty until its app is updated.

## 0.98.0

Carries the panel app 0.108.0: one icon for each device everywhere, and a picture you choose for each room.
Update the add-on first, then the app.

- A device has one look (an icon, a 3D picture, or a cover's drawing): change it on one card and it changes in
  its room, on My dashboard, in the groups it is in and on every panel. Nothing is written to Home Assistant.
- Under Change icon: Everywhere, or This card only, which leaves the device as it is elsewhere.
- A group's icon is its own and never changes its devices'. In a group's settings, tap a device to change its
  icon everywhere.
- Room picture: choose any of the 17 pictures for a room, or Automatic (Home Assistant's picture if it has one,
  else by the room's name). It is apart from the room's icon in the menu. On the panel: edit mode, the room's
  pencil or its card. In the add-on: the room's pencil or its card.
- Cards from before that showed one device differently are made one, once: the look of its card in its room
  stays, else the icon set in Device types, else its card on My dashboard. The add-on's log names each card
  that changed.
- A light with no icon chosen no longer takes the picture chosen for its group.

## 0.97.1

Carries the panel app 0.107.0, the same as before. Fixes panels shown as up to date while the add-on had not
got the panel app.

- The add-on gets the panel app from GitHub when it is installed or updated. If that fails, it now gets it by
  itself while it runs: at once, then after 1, 2, 5, 15 and 30 minutes, then every 30 minutes. The file is
  used only if its size and SHA-256 are right. The add-on starts and works meanwhile.
- The file it gets this way is left out of Home Assistant's backups.
- The page says when the app is not on the hub, why, and when it is tried again: in the panel's Panel app box,
  the lists of panels, the notifications and Install on a new panel. A panel on an older app is never shown as
  up to date, and Update shows only when there is an app to send.

## 0.97.0

Carries the panel app 0.107.0: a new ground under room names. Update the add-on first, then the app.

- A room's name stands on one soft gradient over the card's whole width, rising from its foot to just past the
  name, in place of the oval patch behind it. Near white in the light theme, near black in the dark one and on
  a room's own picture from Home Assistant.
- It follows the name's height, not the card's, so on a tall card most of the picture keeps its full colour.
- The same in the designer.

## 0.96.0

Carries the panel app 0.106.0: cards are set up faster, and every empty square takes a card. Update the
add-on first, then the app.

- Designer: tap a card and all its settings show beside the screen at once, with no Edit settings button and
  no window over the page: name and icon, look, control, size, then the advanced ones. Each change shows on
  the card as it is made. "Starts on" is no longer hidden under More options.
- Designer: two buttons above, Add and Card settings, go from one to the other in one tap, and a card just
  added shows its settings there. On a narrow page they are under the screen.
- Designer: the room being set up is the first in the Add list, and Ask before acting shows only for cards
  that act on a device.
- Every empty square has a +, however small, on the panel and in the designer; before, only whole 2x2 ones
  had it. A new card takes the square's size where its type can be that small, else its least size over the
  square and the free cells beside it. With no room there it goes in the first free place, and a line says so.

## 0.95.0

Carries the panel app 0.105.0: better room pictures. Update the add-on first, then the app.

- The evening pictures of all 17 kinds of room, for the dark theme, are lit anew: warm pools of light on the
  walls, hidden light lines, the dusk at the windows, and richer walls, wood and floors in place of dark grey.
- The day pictures, for the light theme, have fuller colours.
- The garage has a new car: a modern SUV.
- The fade under a room's name is behind the name and its state only, so the rest of the picture keeps its
  colours at every card size. The same in the designer.

## 0.94.0

Carries the panel app 0.104.0: a picture for every kind of room. Update the add-on first, then the app.

- A room with no picture in Home Assistant shows one of its kind on its card: living room, bedroom, kids'
  room, kitchen, dining room, cinema, office, bathroom, entrance, stairs, store, laundry, garage, garden,
  pool, gym, or a plain room for one that says nothing of itself. By evening in the dark theme, by day in the
  light one. A picture set in Home Assistant still comes first, and nothing changes there.
- The kind comes from the icon chosen for the room in the side menu, else from its icon or its name in Home
  Assistant. The crown, moon, star and heart are only signs: the room keeps its picture.
- The fade under a room's name stays in its corner, so the picture is clear at every size.
- The designer shows the same pictures, and room pictures and cameras there fill their card again.

## 0.93.0

Carries the panel app 0.103.0: one look for every page and window of the panel, and all of it in reach on a
4" screen. Update the add-on first, then the app.

- Settings: each section in its own rounded frame with its note under the title, one size of text, and one
  look for buttons, choices, switches and fields. What is chosen is gold everywhere. The pages' icons are of
  the menu's family. Section titles are no longer hidden by a long note.
- The windows for adding cards, a new group, rooms and floors share one frame, with their buttons in the bar
  at the top. On a 4" screen they take the whole screen.
- 4" screens: the windows of the lights, a light group, the air conditioning, the sound, the intercom and
  the curtains fit, their main controls in sight. The set point of a small air conditioning card keeps clear
  of − and +. Small sensor and scene cards show their value whole.
- A light that is only on or off has its power button in its window too. The sound's window has the card's
  volume bar, and no empty space under it. The curtain's window has its 3D picture in its header, and a light
  plate behind its large picture in the light theme.
- Light theme: coloured words are darker, so they can be read.
- The clock and the weather are as large as their card allows. Temperatures always have a decimal point, and
  the figure stays before its unit in Arabic.
- The handle of an upright light bar no longer covers its icon near the top, and a wide lamp no longer goes
  under the power button.
- While editing, the dots count the screens that hold cards, then a + for the empty one.
- A long press on a card that has no window does nothing, instead of acting as a touch.
- Upright 10" screens: the windows of the lights and the air conditioning use the height there is, and the
  window for adding cards shows the names whole. The ready colours stay in one row.

## 0.92.0

Carries the panel app 0.102.0: names whole and levels readable on small cards, on a 4" panel above all.
Update the add-on first, then the app.

- A long name is written whole wherever the card has room for it: a little smaller, or on two lines (three
  in a narrow card). It is never broken inside a word; with no room at all it ends after a whole word.
  This holds for every card, and for each light, cover and speaker in a group.
- A level's percentage no longer meets the end of its bar. On a bar too short for both, the percentage
  stands above a slim bar, in the same place and with the same touch area; on a longer one it moves to
  the side that has room. Lights, covers, groups and volume, from 0 to 100.
- A sensor two cells wide and one high shows its name over its value: on a 4" panel the name was missing.
- The buttons at the foot of a tall air conditioning card are no longer cut on a 4" panel.

## 0.91.0

Carries the panel app 0.101.0: the panel's new menu, with the rooms you choose in it. Update the add-on
first, then the app.

- The menu shows icons only, and the name of the open page. Home, Rooms (a block across the menu), the
  rooms chosen for this panel, the apps, the intercom and Settings. Nothing moves when a page opens. An
  upright or square screen has it at the bottom.
- Each panel has its own rooms in the menu, or none, which is how it starts. Choose them on the panel
  (Settings, Side menu) or here (Panels, the panel, Settings, Side menu): tap a room to add or remove it,
  drag to order, tap its icon to change it. Saved at once.
- The page says how many rooms fit on the panel. More can be kept: they wait, and open from Rooms. A room
  deleted from the panel leaves its menu.
- A room's icon comes from its icon in Home Assistant, then from its name. One chosen here is for every
  panel; on a panel, for every panel with the project permission, else for that panel only.
- On the panel, the menu stays beside the settings, and closing them returns to the page you were on.
- About lists the licences of the icons and the fonts. The menu's icons are Phosphor Icons (MIT).
- Messages at the bottom of this page are centred.

## 0.90.0

Carries the panel app 0.100.0: the 3D picture of a speaker can be chosen. Update the add-on first,
then the app.

- A sound card's settings offer the 3D pictures, as the other cards' do. Without a choice, the
  picture stays the automatic one.
- A speaker group, the panel's own or a Home Assistant group: its settings list each speaker, and a
  touch on one picks its picture. It shows in the group's rows, in its window and in the speaker's own
  window. When all the speakers have the same picture, the group shows it too.
- Five new pictures, each off and playing: bookshelf, floor-standing, ceiling, in-wall and outdoor
  speaker. Beside them: smart speaker, soundbar, audio receiver and television.
- The same choice is in the screen designer.
- A speaker group can be made on the panel (New group), and its speakers added or removed in its
  settings, as for lights and covers.
- An icon of Home Assistant's chosen for a sound card now shows on the panel too.
- A track without artwork after one with artwork shows the speaker's picture where Home Assistant
  sends the artwork as empty.
- An app older than 0.100.0 keeps the choices when it saves, and shows the automatic picture.

## 0.89.0

Carries the panel app 0.99.0: a new sound card, and new group cards for lights, covers and speakers.
Update the add-on first, then the app.

- Every size: the picture has its own space with no text or button over it (a cover's artwork is the
  exception), the name and the state are on two lines, and the main button is on the name's line
  where there is room. A group shows its devices as small segments, then as small pictures, then as
  full rows, as its card grows.
- Sound: the artwork fills the card and fades into a colour taken from it, with play and volume
  under it. With no artwork, the 3D speaker. It can now be as small as 1x1.
- Speakers: a group shows each speaker with its own volume. A touch adds a speaker to the group or
  takes it out, where Home Assistant can join it (Sonos, HEOS, Music Assistant); any other speaker is
  played or paused by itself. The volume of all keeps the difference between the rooms.
- Lights: each lamp shows its own picture and state in place of the white marks, and is dimmed in its
  row. White temperature and colour are beside the brightness bar.
- Covers: one large picture on a small card, each cover's own on a large one. Open, stop and close
  are one capsule that is never cut.
- A Home Assistant group of speakers shows and controls each of its speakers, as groups of lights and
  covers do. A panel may join only speakers that are on its own cards.
- The screen designer draws these cards as the panel does.
- In Arabic, a percentage inside a sentence reads the right way round.

## 0.88.0

Carries the panel app 0.98.0: 3D pictures that were grey show their real material.

- Wood with its natural grain, a different one from picture to picture: the lit shelves (frame,
  shelves and back), the wardrobe, the kitchen fronts, the bed's frame and floor, the unit under the
  TV light, the wall slats, the house's cladding, the blades of both ceiling fans, the standing desk,
  the fireplace's mantel and logs, the hot tub, and the doors of the lock, the door contact and the
  entrance.
- Natural stone in its own colours: the wall washer, the in-ground uplights and the gate pillar.
- Also, for the same reason: the pool, the two pool waterfalls, the fountain, the stepping stones of
  the path lights, the lanterns' deck, the tripod lamp's legs, the stair handrail and the floor under
  the curtain light. The marble of the stairs is as before.
- Off, the material shows in neutral light. On, the light falls on it in the lamp's real colour, and
  only the lit parts take that colour.
- Same view, size and place on the card, and the same motion for the door, the desk and the fans.

## 0.87.0

Carries the panel app 0.97.0, the same as before: only the add-on needs the update.

- The card of a Home Assistant group of lights or covers shows each of its devices, with its own
  picture and state, also when they have no card of their own on that panel. Before, such a group was
  drawn as one device.
- Each of them can be controlled alone from the group's card and its popup, as in a group made on the
  panel: a touch, the brightness, ▲ ▼ and the position. The group's own buttons still control all.
- What a panel may read and control grows by exactly this: the lights of a light group and the covers
  of a cover group that has a card on that panel, for as long as it has one and they are in the group.
  Not the devices of a scene, of a group inside a group, or of any other kind of group. What may be
  put on a card, and who may edit it, is as before.

## 0.86.0

Carries the panel app 0.97.0: group cards take the 3D pictures.

- A group of lights shows a light fitting at every size where one light does, in its popup, in the
  card settings and in the screen designer: the one chosen for it (it was ignored before), else what
  its name says, else the fitting all its lights have, else a ceiling light. The card says how many
  are on, with a dot for each light, and large cards list the lights, each with its own picture.
- A group of covers shows the 3D pictures at every size: each cover's own, as large as fits, else one
  for all with how many are open. On a large card a touch on one cover moves it alone. The drawings
  stay as they were where they are chosen.
- Groups of switches, doors and windows, and readings show what all their devices are: a group of
  pumps a pump, a group of windows a window.
- The same for a Home Assistant group. The icon Home Assistant gives every light group no longer
  counts as one you chose.
- A Home Assistant group whose devices are not all on the panel is drawn as one, from its own state,
  and says how many devices it has. A group of covers said "Unavailable" before.
- A light group's card two cells wide and high has no brightness bar now, as one light's card: a long
  press opens the brightness.
- The layout format is the same as before. Update this add-on before the panel app.

## 0.85.0

Carries the panel app 0.96.0: pictures that fill their card at every size, and a new switch card.

- The pictures of lights, switches, covers, fans, locks and scenes are as large as their card lets
  them be, at every size from one cell up, and clear of the name, the state and the buttons. They
  had one fixed size before, whatever the card's.
- Switches have a new card: a large 3D picture, lit from behind while on, the name and state under
  it, or beside it with a power button on a wide card. Without a picture chosen it shows what the
  switch's name says (a waterfall, a fan, a pump, a water heater...), in English, Arabic, French or
  Spanish, else a wall switch. An icon set in Home Assistant still counts.
- Setting a cover by touch on its 3D picture: its edge is now exactly under the finger, and stops
  there. It went further than the finger before, up to a tenth on a shutter. A touch sets the place
  touched, as on the drawings, instead of opening or closing it whole; the buttons do that.
- While a cover moves, its state says where to: "Opening... 40% → 75%".
- The card of a light that dims, two cells wide and four high, has its picture too.
- The screen designer shows the same pictures at the same sizes.
- The layout format is the same as before. Update this add-on before the panel app.

## 0.84.0

Carries the panel app 0.95.0: 3D pictures of the devices, and a new card settings window.

- 3D pictures for lights and devices: 96 light fittings and 97 devices (covers, doors and gates,
  climate, security, power and water, media, kitchen, outdoors, hotel), listed by category with a
  search in English, Arabic, French and Spanish.
- What has a percentage moves with it: curtains, shutters, blinds and their slats, shades,
  awnings, projection screens, garage doors, gates, doors, windows, skylights, pergolas,
  barriers, tanks, batteries and valves are drawn at the real position, and move smoothly to a
  new one.
- A lit light shows its real colour on the picture. A light with colours has a dot on its card
  in the colour it has now: a tap opens the light's window on Colour.
- A cover's Type (curtain, shutter, blind, shade, awning, screen, garage, gate, door, window,
  skylight, pergola, barrier) is chosen in its card's settings; Automatic is as Home Assistant says.
- The drawings of before stay for the curtain, the shutter, the blind, the shade, the garage and
  the gate, with their colours: Look on the card chooses 3D or Current drawing, at any time.
  Covers show 3D until Current drawing is chosen.
- The card settings window on the panel is new: the card as it will look beside its settings, its
  sizes as tiles, and its icon from the 3D pictures or Home Assistant's icons by category.
- New settings: the AC's modes and fan speeds that show, the button for the air's direction, and
  the control of a blind's slats. Only what the device can do is offered.
- The screen designer has the same settings, pictures and icon pickers.
- Update this add-on before the panel app. The layout format is the same as before.

## 0.83.0

Carries the panel app 0.94.0: the last differences from the approved redesign.

- A room's name at the top opens a short list of the rooms to go to one. On Home and on the
  Rooms page the title is plain: the Rooms button opens the rooms.
- The Rooms page: after the floors, Scenes and Groups, every room's scenes and groups (a card of
  several lights or covers) in one place, each once. Nothing new is stored.
- Edit mode: + Add at the top adds a card in the first free spot of the screen shown, and
  "Screen 1 of 2" shows beside the dots.
- The curtain window: Closed, its positions from low to high, then Open.
- The light window: the brightness bar in the redesign's bright orange for every light, coloured
  ones too; the white mode is called Tone; the kelvin is no longer in the state line (it stays
  beside the level and on the Tone bar).
- The AC card shows four modes, as the redesign; all of them are in its window. The swing mode
  "both" reads Both, as Home Assistant names it.
- A picture of its own for the floor lamp (fixture floor), rendered as the other fittings: the
  card no longer shows a small line icon. The screen designer shows it too.

## 0.82.0

Carries the panel app 0.93.0.

- Home and Rooms on the panel: the rows share the whole height down to the page dots, so no empty
  strip about a card tall is left under the last cards, at every size and orientation.
- Edit mode on the panel and in the screen designer: a selected card is resized from any of its
  four sides and corners. Dragging its start or top edge grows it that way and keeps its other
  edge where it was; the cards in its way move on, as before.
- The panel's bottom bar on 4" screens: the names under the icons have room for their whole line,
  so no letter is cut (in Arabic the parts of ر, ي and إ under the line were).

## 0.81.0

The panel app checked screen by screen against the approved redesign, at 4", 10" and 11", portrait
and landscape, in English and Arabic, and brought in line with it (app 0.92.0).

- 3D icons: the redesign's own icons (scenes, AC, curtains and shutters by how open they are,
  locks, fans by speed, readings, weather, speakers, lamps) as pictures in seven tones, built by
  `tools/build_panel_icons.py`. A floor or table lamp with no fitting picture shows the 3D lamp.
- Fonts: numbers and titles in Red Hat Display, the add-on's, with the Arabic of IBM Plex Sans.
- Colours: the redesign's card faces (a darker face for lights, a warm edge when lit), surfaces,
  rail and gold accent; page dots as the redesign's.
- Cards: room tiles with their scene when they have no picture; readings, weather and the clock
  with large numbers and a small unit; scenes with Last run; the AC card with its ring, its
  modes at the foot and no fan column on a narrow card; curtains with the window across and the
  buttons spread; the light card's gold bar and pills; media in three sizes over the blurred
  cover, the gold play button, the large card's cover and title opening the player.
- Colour strips: a strip that takes colours shows, at M and L, the redesign's colour card: the
  colour wheel with the light's colour on it, its power, its name and colour and level, pale violet
  when on. A strip that is white only keeps its fitting's picture.
- Popups: the light's fitting and level on the left and its brightness bar, whites and colours
  on the right (the colour wheel under the picture in colour mode); the AC's dial with its modes
  as tiles and fan speed, swing and preset as segmented rows, and a note that only what the AC
  reports is shown; the player with its cover and track, its buttons and volume (with - and +).
- Arabic: Western digits in the clock and dates, as the redesign, and a number before its unit
  (25.4 °C) in every language.
- Edit mode: pill buttons, a faint outline on each card and gold on the one chosen, empty cells
  as faint dashed boxes. Settings: the chosen page tinted gold, page names bold at the start.

## 0.80.0

One way to add a panel, and the panel app in the add-on's fonts (app 0.91.0).

- Add a panel: one button (side menu, Home, Panels, the welcome) opens one window with the panels
  waiting to pair and the three ways to install: from the panel's browser (the simplest), over adb,
  with its limits in short, and over adb as device owner, for the advanced, in red: it needs a
  panel with no account at all, and if the accounts cannot be removed a factory reset erases all of
  the panel's data. The adb setup takes the way chosen, with no checkbox.
- Project and panel Display: the screensaver's style (sky by time of day, or the clock only), its
  weather and its moon, as on the panel.
- Back from other apps after (seconds) moved to Apps, with the panel's own name.
- Names as on the panel: Rooms and floors; in Arabic, the PINs and the Display page.
- The page opens again when a data folder was removed while the hub runs.
- The panel app's text in Red Hat Text and IBM Plex Sans Arabic, the add-on's own fonts, at the
  same sizes. On a narrow screen the screensaver's weather goes under the date.

## 0.79.0

The panel's new look, every part of it (app 0.90.0). Update the add-on before the panels: it
knows the new media card and the screensaver's new settings.

- One shell for every screen size, from 4" to 15", standing or lying: the bars, the grid and the
  text sized from the screen itself.
- Every card in the new look, with popups and calls to match: a door's call with its camera
  filling the screen.
- Edit mode: a card touched once is selected, with handles to resize it cell by cell and S, M, L
  and XL; a card dropped where others are moves them to the first free place (or the next screen)
  instead of being refused; dragging a card to the top bar removes it; + then Add puts a card in
  two touches.
- Groups made on the panel: New group picks a kind (lights, covers, switches, fans, locks, number
  sensors, doors and windows), 2 to 12 devices and a name. A sensor group shows the average,
  lowest or highest; a doors and windows group says All closed or how many are open; a lock group
  locks the open ones at once and asks first, naming each door, before unlocking them all. Nothing
  is created in Home Assistant.
- A media player card at 2x2, 4x2 and 4x4, for one speaker or several: cover, title, play and
  pause, previous and next, volume; a large popup with all of them. Only the buttons the player
  can do are shown. The add-on fetches the cover itself, and no Home Assistant token reaches a
  panel (an entity_picture carrying one, or an access_token, is never sent).
- The screensaver: the sky by the time of day, kept dark, the sun on its arc from sunrise to
  sunset, the moon in its phase and the stars at night, from Home Assistant's latitude and
  longitude, with the project's weather beside the clock; or the clock alone. Style, weather and
  moon are new settings of the panel (Settings > Display > Screensaver).
- The project's sources (weather, outdoor temperature, power) are followed by every panel, read
  only, so the top bar and the screensaver show the weather with no weather card.
- Settings: in three groups, one touch from the list on a wide screen, the list then the page on
  a narrow one, and Back after a link returns to the page it came from. Who can do what (each
  role's permissions) is in Lock and PINs; camera video alone under Advanced in Display; the full
  lock, maintenance and adb in their own Panel lock group; the names as on the add-on's page
  (Display, Guest, System buttons, Panel settings, Dimmed brightness, Make these the project's);
  a guest is not offered the settings pages' permissions; the Project page says the defaults for
  all panels are set on the add-on's page.

## 0.78.0

Light fittings shown as pictures, the first step of the panel's new look (app 0.89.0).

- 30 light fittings, each a picture rendered in 3D: chandeliers, pendants, ring and square lights,
  a ceiling panel, downlights, a grille, an LED strip, classic and magnetic tracks, wall lights,
  stair lights, and garden lights for the lawn, a tree, a bollard and a post.
- On the panel a light card shows its fitting off, and lit when the light is on: brighter as it
  dims up, in the tone of its colour (warm, neutral, cool, red, green, blue or purple). The light
  popup and the fitting picker in edit mode show the pictures too, the picker with each name.
- In the screen designer a light card shows its fitting's picture, and the fitting setting offers
  the pictures with their names.
- A card set to Ceiling or Chandelier keeps working and shows a picture in their place; these two
  are no longer offered for new cards. Floor lamp and Table lamp stay as line icons.
- The add-on's page files in .webp are sent as images on every system.

## 0.77.1

Apps from a repository go only on the panels picked for them.

- Add to library (F-Droid or GitHub) puts the app in the library only. The add-on downloads and
  checks its file, but no panel gets it: the library shows it as On no panel yet, with Choose
  panels.
- In the library, the app's Install on picks one panel or several (there is no All panels for an
  app from a repository). Only those panels install it, when it is saved: with no tap where the
  panel app is Android's device owner, with Confirm on the panel elsewhere. A panel can also pick
  it in its own Settings > Apps.
- Updates: a newer version is downloaded only with Update or Update all. Then the panels that have
  the app install it by themselves, silently where the panel app is the device owner, and no other
  panel gets it, one paired later included.
- An app that add-on 0.76.0 sent to all panels stays on the panels paired now; a panel paired
  later does not get it.
- An update signed by another key is still refused.
- An app sent as a file is unchanged: on all panels unless its panels are chosen.

## 0.77.0

The screen designer and the intercom page in their new look. Carries the panel app 0.88.0.

- Screen designer: the panel's pages as tabs (My dashboard, each room, the rooms menu), undo and
  redo, how many changes are not sent yet with Discard and Send to panel, and the selected card
  in a side panel: its sizes (those its shape allows, greyed where there is no room), its exact
  width and height when its size is free, Edit settings and Remove.
- A card is moved by dragging it and resized by dragging its edge or corner, with the mouse or
  a finger, by whole cells. Its size shows while dragging; where there is no room it turns red
  and goes back. Dropped onto another card, the two swap. On the keyboard, the arrows move the
  selected card and Shift with the arrows resizes it. A tap selects a card, a second tap opens
  its settings.
- Each panel's own grid: the panel app 0.88.0 tells the add-on the grid its screen lays out
  (12 x 8 on a 10" panel, fewer columns on a smaller one, rows by its height), and the designer
  draws that grid, in the screen's shape, with the cards that move to screen 2 named under it.
  Until a panel says so, the designer draws a 10" panel's 12 x 8.
- Intercom: tiles at the top (doors connected, panels ready for calls, the call server), a card
  per door with its camera's picture, whether it is connected, the panels it rings and how it
  opens, with Test call (rings the door's panels as the door would; what is said on the panel
  that answers comes back, and Home Assistant is not told) and Open now (as Home Assistant's
  Open button; a door that opens with a code during a call cannot open from here). A door's
  settings open in a drawer. The call server, the SIP log and other call servers are under
  Advanced.
- There is no call log in the add-on, so the page has no list of recent calls.

## 0.76.0

Apps from F-Droid and GitHub. Carries the panel app 0.87.0.

- Apps: one Add from a repository button opens a dialog with two tabs. Apps lists F-Droid's apps
  (with search) and the GitHub repositories added; Add to library downloads one into the library,
  and every panel then installed it at once (with no tap where the panel app is Android's device
  owner, with Confirm on the panel elsewhere); since 0.77.1 it goes only on the panels picked for
  it. Repositories turns F-Droid on or off, adds a
  GitHub repository by its link (as Home Assistant adds add-on repositories), removes one, and
  takes an optional GitHub token.
- A short warning in the dialog: apps from added repositories are not checked by us.
- F-Droid's list is read at most once a day and kept as a small summary; each GitHub
  repository's latest release is asked at most every 6 hours, then only if it changed, to stay
  within GitHub's limit of 60 requests an hour. The token raises that limit; it is kept out of
  the backup and never shown again. Each file is checked against the SHA-256 its repository
  gives.
- Updates: a newer version in an app's repository shows in the library as New version, with
  Update, and Update all when there are several. It is downloaded only then, and the panels that
  have the app then install it by themselves.
- An app published as one .apk per processor: each panel gets the one for its processor (the
  panel app 0.87.0 says it; an older one gets 32-bit ARM first). A panel with none of them shows
  "no file for its processor".
- An update signed by another key than the version in the library is refused, from a repository
  or as a file: Android would refuse it on the panels.
- The added repositories are in the project's backup.
## 0.75.1

Fixes to the new management page, after a test on a paired panel.

- The logo next to the name, and the browser tab's icon, are the add-on's own Dar Hub icon; the
  Beta add-on shows its Beta icon, and its name reads Dar Hub Beta.
- Apps: a stray "null" no longer shows under the add box. The page has one add button at the
  top, Add an app file. The App library comes first, with its search box always there (it was
  hidden while the library was empty), then the Add an app file box, whose drop area opens the
  file picker when clicked.
- Panel > Settings > Apps says how apps reach that panel (with no tap where the panel app is
  Android's device owner, or with Confirm on the panel), and opens the project's library.
- Secrets (the integration's, the doors' passwords) have a Copy button beside Show.
- Intercom: the doors' card is Doors, with Add a door at its top; External SIP servers is now
  Other call servers, and Add a door points there for a door on another server.
- Device types: on a narrow screen each device's fields go one under another, none cut off.
- The design: a small room tile keeps its icon clear of its name, and a short one shows the
  name only.

## 0.75.0

The management page in its new look.

- Its own fonts, carried in the add-on and never loaded from the internet: Red Hat Display for
  titles, Red Hat Text for the rest, and IBM Plex Sans Arabic for Arabic, still right to left.
- A top bar with the logo, the version, the project, and a bell that counts the warnings and
  lists them, each with its action. The side menu in groups: Overview (Home, Panels and each
  panel), Add a panel (Pair a panel, Install the app, Set up over adb), and the project's pages
  (Project, Home Assistant, Sound and calls), each a page of its own.
- Home: a greeting with the project and whether Home Assistant is connected, the installer-PIN
  warning, the first pairing request with its code, a Services card (Home Assistant's devices and
  rooms, the intercom's doors, AirPlay), and each panel as a card. With no panel yet, Home shows
  the first panel in three steps.
- A Panels page with each panel's own settings, and pairing on a page of its own, in three named
  steps (Approve, Name and rooms, Send).
- A panel's page: its state, device and app under its name, Design and Settings as a switch,
  settings sections as chips across the top, and each setting marked From the project or Own
  setting. A card's settings open in a drawer at the side, the panel still in view.
- Add door in four steps: the brand (Dahua, Akuvox, Hikvision or other SIP), where it registers,
  which panels ring with its camera and how it opens, then the account to enter on the door and
  whether it has registered. A form only: nothing is set up on the door by itself.
- States as coloured pills throughout (panels, doors, servers, AirPlay).
- The integration's secret hint names Dar Hub in Arabic, French and Spanish too.
- Carries the panel app 0.86.0.

## 0.74.0

The Dar names and icons.

- The add-on is named Dar Hub, with its own icon and logo in the add-on store, and the store
  repository is named Dar Hub. The beta add-on is Dar Hub Beta, with its own icon and logo.
- The companion integration is shown as Dar Hub (integration 0.8.1): its setup, its messages, and
  the doors' maker. Panels show Dar Panel as their maker. Its domain, wall_panel_hub, is unchanged,
  so nothing needs to be set up again; an entry set up before keeps the title it was given then.
- The panel app is named Dar Panel, with a new launcher icon (an adaptive icon, with a themed
  monochrome layer), and its texts name Dar Hub.
- The sidebar entry stays Wall Panels.
- Carries the panel app 0.86.0.

## 0.73.0

The management page reworked, and managed apps on panels that are not the Android device owner.

- A home page with every panel's state: online or last seen, its app version or the update it needs,
  the full lock and how it connects.
- One icon picker for cards, rooms, floors and device types: the common home icons first, then a
  search over every icon.
- Permission presets for each PIN (Guest, Family, Installer), taken from the hub's own defaults per
  role, with the full table behind "Show every permission".
- A panel's apps in one list, with an Installed switch and an Allowed to open switch, and a search.
- Add door as a short sheet: the brand (Dahua, Akuvox or other) fills in how such a door usually
  opens, and once added the sheet shows the door's account and what to enter on the door.
- The page is always dark, in the Smart Electricity palette, and fits small screens: the menu folds
  behind a button below 900 px, forms go to one column, and the settings tabs wrap.
- Settings tidied: the PIN rule first, the integration secret explained, door passwords hidden behind
  Show, the AirPlay password typed only after Set or Change.
- Managed apps on a panel that is not the device owner: the panel installs and updates them, and
  Android asks for a tap on its screen. The add-on shows "Waiting for a tap on the panel", and says
  when the panel app may not install apps ("Install unknown apps" off). An install declined or left
  30 minutes is not asked again for that version, until Installed is turned off and on for that
  panel. The device owner still installs with no question; removal and the options stay the owner's.
  Panel apps older than 0.85.0 still show "needs the device owner".
- A panel let to install apps later tells the hub when it comes back to the screen, and tries again.
- The panel app sees every managed app it installed, also one with no launcher icon.
- Carries the panel app 0.85.0.

## 0.72.0

Compatibility between versions, first batch (docs/audit-10-compat.md): every mix of versions either
works or says which side to update.

- The hub tells each panel its version and the layout formats it serves as it connects. A panel
  newer than its hub says "update the add-on" on entering edit mode, before any change, rather than
  after a refused save. A panel's system page shows the hub's version.
- A panel whose app is older than the layout formats the hub serves is told so ("update the app")
  instead of staying silent on its last layout, and the add-on marks it in the panel list and on its
  page. The update the hub offers still reaches it.
- The companion integration (0.8.0) tells the add-on its version. While Home Assistant still runs an
  older one, waiting for a restart, the add-on says so at the top of its page.
- A test now stops any change to what a layout holds without a new layout format: an older app saves
  back only what its format holds.
- Carries the panel app 0.84.0.

## 0.71.0

Security review, second batch: the local network encrypted (docs/lan-tls-plan.md).

- The hub makes its own certificate on its first start and serves the panels on an encrypted port
  as well, 8766 (the new `tls_port` option). The certificate is kept in the backup: a hub restored
  from it is the same hub to its panels. Panels trust it by its key's fingerprint, not by a name, so
  the hub's address may change.
- Paired panels move to the encrypted port by themselves once they take app 0.83.0, with nothing to
  do and nothing shown. On their first encrypted connection the hub hands them a new key: the one
  that crossed the network in clear stops working once the panel has saved the new one. From then on
  the hub refuses a moved panel's key, files and sounds on the plain port; Home Assistant's
  integration on the same machine still carries panels reached through Home Assistant's address.
- Pairing a new panel on the local network goes over the encrypted port, and the 6-digit code the
  installer compares is made from the hub's fingerprint: someone in between cannot make the panel's
  code and the add-on's agree. The add-on shows "Waiting for the panel" for the moment before the
  code is ready. A setup over adb hands the panel the fingerprint itself.
- A panel's page says when its connection is not encrypted yet, or goes through Home Assistant's
  address.
- The plain port 8765 stays, for older apps, the install link and Home Assistant's integration.
- New dependency: cryptography (Apache 2.0 / BSD).
- Carries the panel app 0.83.0.

## 0.70.0

Security review, first batch (docs/audit-9-security.md).

- Through Home Assistant's address, the companion integration (0.7.0) forwards a pairing status
  only for a pairing request's id: an id holding an encoded "/" could reach any page of the panels'
  port from the internet.
- The integration takes a few pairing requests a minute and a bounded number of panel connections
  from each address. A pairing request through Home Assistant's address shows as such in the
  add-on, and never pushes a request from the local network out of the list.
- A pairing request that would take the place of a paired panel says so before it is approved.
- The page warns while any paired panel has no installer PIN, its own or the project's: anyone at it
  has every permission and can release the full lock. A panel's own settings say the same (app
  0.82.0). Under the PIN fields, a hint: 6 digits or more, not another project's PIN.
- A panel's own display settings (theme, language, screensaver, title) are now checked by the hub
  with the PIN entered, as every other change. Panels send that PIN from app 0.82.0 on; until a
  panel updates, a display change made on it is kept only where a guest may make it.
- Carries the panel app 0.82.0.

## 0.69.0

- The panel app is signed with its own release key from app 0.81.0 on, for good. Panels with an
  earlier app take it as an ordinary update, from this add-on or over adb: the app carries the old
  key's handover, so their settings, pairing and device ownership stay, with no reinstall. An app
  signed with the old key alone can no longer replace it.
- The panel app needs Android 9 or later from app 0.81.0 on. The hub offers it to no older panel,
  and says so on the panel's page; a setup over adb stops before installing on one.
- Carries the panel app 0.81.0.

## 0.68.0

- Other apps on the panels: send an .apk, the split .apk files of one app, or an .apks / .xapk
  bundle in the project's Apps section, choose its panels (all, or some), and the hub installs it
  on them with no tap where the panel app is the Android device owner (app 0.80.0), on the local
  network. A newer version replaces it and updates its panels; an older one is refused. A panel
  that is off catches up when it connects. Each panel's state shows for each app.
- Options for each app: block its removal, grant its permissions, hide it, suspend it. They also
  apply to an app the panels have already, such as a vendor's, managed with no file.
- Remove from panels uninstalls it with its data; Stop managing leaves it installed and undoes its
  options. A panel taken out of an app's panels keeps the app.
- A panel's own settings show the managed apps, and take the panel in or out of each.
- The settings pages are split into sections, for each panel and for the project; each field says
  whether it is the panel's own or the project's. Copying a panel's settings to every panel now
  copies the lock, adb and app return settings too, not only the display ones.
- The managed apps' list is in the project's backup; their files are not.
- Carries the panel app 0.80.0.

## 0.67.0

- Set up a panel over adb from the add-on: type its address (or search the network), and the hub
  installs the app it carries, grants what the panel needs, makes the app the Android device owner
  where Android allows it, compiles it, starts it and pairs it, with no touch on the panel. Each
  step shows as it goes, with the reason when one cannot be done (accounts left on the panel,
  another device owner, an app signed with another key). Wireless debugging on Android 11 and
  later pairs with the code the panel shows.
- A panel that is not the device owner offers the same, in its Panel app box: its pairing is kept.
- A new display setting, for the project and for each panel: adb after the setup of a device owner
  panel, closed by default; the installer's maintenance opens it for its time.
- Carries the panel app 0.79.0.

## 0.66.0

- Full lock for panels whose app is the Android device owner (app 0.78.0): only the panel and its
  allowed apps run, with no Home, recent apps, notifications or power menu, the status bar and the
  lock screen are off, and the intercom's microphone is granted. Two new display settings, for the
  project and for each panel: Full lock (on by default) and how long the installer's maintenance
  lifts it (10 minutes). They do nothing on a panel that is not the device owner.
- The panel's Panel app box says whether the panel is the device owner.
- On such a panel, app updates from the add-on install with no tap.
- Carries the panel app 0.78.0.

## 0.65.0

- Panel app updates from the add-on: each panel says its app's version when it connects (app 0.77.0
  and later), and the panel list marks those this add-on carries a newer app for. Update one panel
  from its Settings tab, or all with Update all. The panel downloads the app with its own key,
  checks it, and Android asks for one tap on the panel; the page follows it (downloading, waiting
  for the tap, not updated and why, up to date). Never the same or an older version.
- The app's profile (.dm) goes with it, so Android compiles the app at install and the panel is not
  slow after an update.
- Carries the panel app 0.77.1.

## 0.64.0

- The add-on carries the panel app made with it (0.76.6): its file is fetched once, when the
  add-on is installed or updated, from the add-on's own GitHub release, and checked against the
  SHA-256 this release records. The add-on then works offline. If the download fails, the add-on
  still installs, and its page says the app is missing.
- Install on a new panel: a button under the panel list opens a local link for the new panel's
  browser (http://<hub>:8765/get/<4 digits>). It shows a page in the browser's language with the
  app to download. The link lasts 30 minutes, closes with its button, on a restart of the add-on,
  or after ten wrong codes, and gives nothing but the app's file.

## 0.63.0

- A panel's settings page is told which roles' permissions the one who opened it changes (app
  0.76.0 shows those only).
- A theme, language or screensaver change made on a panel while it was away keeps what the add-on
  changed since: the newer wins (with app 0.76.0, which says what it had).

## 0.62.0

- A role changes the permissions of the roles below it only: a user given the panel permission no
  longer takes the installer's permissions away on that panel, and the guest never changes the user
  PIN.
- A PIN is checked once a session (each check held the hub some 80 ms), and five different wrong
  PINs from a panel in a minute make its PINs count for nothing for a minute, as on the panel.
- Saving the project's or a panel's settings in the add-on no longer drops the floors' icons.
- Saving settings in the add-on no longer overwrites what changed meanwhile on a panel or in another
  window: the page says so and shows what is there now.

## 0.61.0

- Asterisk's acl.conf is written empty: a [general] section in it is an error.
- The add-on's options are named and described in English, Arabic, French and Spanish.
- Backup: the project page exports the whole project in one file and imports one in place of the
  project here, which is kept as before-import.zip. Restored here or on a new hub, its panels stay
  paired. The file holds the doors' passwords.

## 0.60.1

- Asterisk 20.15 no longer reports errors at each start: the modules of its REST interface (ARI),
  which the hub does not use, are no longer loaded, and the settings it looked for are given (no
  call records). From 99 lines of errors and warnings at 0.59.0 to 35 at 0.60.0, and fewer now.

## 0.60.0

- aiohttp 3.14.5 and zeroconf 0.154.0 (were 3.10.10 and 0.135.0, with 43 and 5 known
  vulnerabilities), jsonschema 4.26.0.
- Built on Alpine 3.23 (3.20 is no longer supported): Asterisk 20.15 and shairport-sync 4.3.7, the
  same major versions as before.
- 64-bit only: armv7 is gone, as Home Assistant ended 32-bit systems in 2025.
- Asterisk no longer loads the modules the hub never uses, so its start fills the log with no errors.

## 0.59.0

- A large home no longer cuts panels off: Home Assistant's answers may reach 64 MB. They were
  limited to 4 MiB, and a panel asks for every device's state each time a page stays on screen.
- A slow request no longer holds a panel up: a camera's or a room's picture, Home Assistant's lists
  and opening a door each run on their own, so taps, calls and their sound go on meanwhile. A room's
  picture now gives up after 20 seconds.
- A damaged file no longer stops the hub or a panel: each file is written to disk before it takes
  its name, the one before it is kept, and a damaged one is set aside with its last good copy back.
  The add-on's page says so. Fields stored by a newer add-on no longer stop the start.
- The intercom's settings can be read by the hub's own user only.
- The intercom, AirPlay and the companion integration failing no longer stop the hub, and the
  doorbell and the servers' links start again after an unexpected failure.
- Supports the add-on's Watchdog switch, and stops cleanly with the add-on.
- A panel paired again stays in its room. A malformed first message is refused without an error in
  the log, and a panel that disconnects badly no longer shows as online.

## 0.58.0

- A light group takes the lamp and upright bars, on by default from 3x2 to 12x3 when one of its
  lights dims. Group cards of those sizes that already exist take this look; the setting turns it
  off.
- A group chooses its colour when on, when none of its lights has a tone of its own, and its look
  when on, when its lights only switch. The panel now draws both on a group, Home Assistant's too.

## 0.57.0

- A light's lamp and upright bars are offered from 3x2 as well, on by default. Cards of 3x2 and 3x3
  that already exist take this look; the setting turns it off.

## 0.56.0

- The lamp of a light's wide card can glow or show its cone: the "When on" setting, the cone by
  default, offered while the lamp shows.

## 0.55.0

- A light's 4x2 card can show its lamp and upright bars, on by default, with a setting to turn it
  off. The setting is offered only where it means something: a card of one light that dims, from
  4x2 to 12x3.
- "Starts on" is not offered while the card shows every bar at once.

## 0.54.0

Update this add-on before the app (0.71.0).

- The hub alone decides for every card type; the panels and the designer carry it out:
  - what a device can do goes to the panels with each of its states, and the project's device
    types count;
  - what a card's settings offer comes from one function, for the panel and the designer alike
    (`wallpanel/card/options`, `/api/editor/card_options`);
  - the catalog holds a named list of each device's attributes, so a device not on the panel yet
    shows as itself in a card's preview and in a draft.
- Layout format 5 holds only what the installer chose. Dimmable lights that an old default had
  turned into plain switches, with no setting to undo it, dim again. Stored layouts are upgraded
  once.
- A dimmable light can be made a plain switch and back, from the panel as from the designer.
- A layout in a format newer than the add-on is refused. It used to lose all its cards.
- Formats older than 4 are no longer read or served: such a stored file is set aside as `.unread`.

## 0.53.0

- Covers: a card takes the colour of the real thing: **Curtain colour** (`curtain_color`:
  white, silver, misty blue, sage, rose or lilac), **Shutter colour** (`shutter_color`: white,
  silver, stone, slate, anthracite or black) and **Blind colour** (`blind_color`: white, silver,
  titanium, steel blue, graphite or black). Panel app 0.69.0 or later shows them; a group offers
  one for each style among its covers.
- The catalog tells a cover's style (`curtain`, `shutter`, `blind`), and an option may ask for a
  feature of any of a card's devices (`any_device`).

## 0.52.0

- Lights: **Colour when on** (`on_color`), for a light with no white tones or colours of its
  own: amber by default, three whites, red, green, blue or violet. Panel app 0.67.0 or later
  shows it; the designer offers it for such a light.
- Lights: the light's own options now come in the order of the panel's settings: fitting first.

## 0.51.0

- The cards' redesign (panel app 0.58.0 to 0.66.0): new card options, in the designer and on
  the panel alike:
  - Lights: **Light fitting** (`fixture`: ceiling, pendant, spots, LED strip, wall, floor,
    table, chandelier, glass panel), guessed from the light's name when not chosen; and for an
    on/off light **When on** (`on_look`: a glow, or a cone of light).
  - Covers: **Quick positions** (`quick_positions`), up to 8, such as `75, 50, Privacy:30`.
  - Scenes, scripts and the scene bar: **Hold to run** (`hold_to_run`), so a passing touch does
    not run them.
  - Sensors: **Warn when high** (`warn_levels`, on): CO2, PM2.5 and humidity in red when high.
- The designer's panel preview in the black finish: the top bar on its own strip, rounded tiles
  with a gap, blank plates where no card is, and the light fittings' icons (from the same file
  as the panel's).

## 0.50.1

- The designer draws a card one cell high or wide small: a smaller icon and the name, side
  by side when it is two cells wide. The name is no longer cut off.

## 0.50.0

- The fine grid (layout format 4): a 10" panel's screen is 12x8 cells, each a quarter of a
  cell before, so cards can be made smaller. Stored layouts move over by themselves, every
  size and place doubled: nothing moves on the screens until a card is resized.
- The designer shows the new grid: one + for each free 2x2 block; widths 1 to 12, heights
  1 to 8, none below a card's minimum.
- Panels running an app before 0.55.0 still get the 6x4 grid: sizes halved (rounded up). A
  card whose cell there is taken by another is laid out after the placed ones. What such a
  panel saves keeps the fine size and place of every card it did not change.

## 0.49.0

- A light card's own settings (app 0.52.0), in the designer as on the panel:
  - which modes the card offers: brightness, tone, colour, of those the light has (none: on / off only);
  - the mode it starts on;
  - whether the level and tone show in its pad;
  - whether a long press opens the popup;
  - for a Home Assistant light group: whether its lights show in the popup.
  The popup always shows all the light can do. A layout's old dimming setting still counts.
- Card settings that are on or off are switches, as on the panel.
- The device list knows which lights take a tone or a colour, and which are groups.

## 0.48.3

- The designer draws a tall light card as a 1x1 one, as the panel now does (app 0.50.2):
  the pad with the power button at its foot beside it, the name below.

## 0.48.2

- The designer shows a light card as the panel draws it (app 0.50.0): its pad, the power
  button and the name; across when wide, standing when tall. The dial when large.

## 0.48.1

- A room deleted takes its room cards with it, on my dashboard and in other rooms, from the
  designer, the panel or the hub. A layout that still had one (a room deleted before) is
  sent again without it, instead of the designer refusing to send it.

## 0.48.0

- Every card is sized freely, width and height cell by cell up to the grid, tall ones too
  (1x3, 1x4...) and wide ones (3x1...), from its smallest (2x1 for a scene bar, a clock,
  the weather). The designer draws each as the panel does at that size: a dial when large,
  a bar across when wide, a bar going up when tall.

## 0.47.1

- A card's setting a device cannot use is not offered: dimming only for a light that dims,
  speed buttons only for a fan with speeds. The designer's preview shows a brightness bar
  for a light that dims only.
- On/off settings read Yes or No, the default already chosen.

## 0.47.0

- One card per function: light, switch, shutter, climate, fan, lock, scene, script, button,
  value and camera, instead of a card type per shape. What a device can do (dimming,
  colours, tilt, speeds) comes from Home Assistant; what the installer chooses is a setting
  of the card: dimming, speed buttons, live video, a power sensor.
- Layouts are converted on their own, nothing lost. Panels with an older app keep getting
  the card types they know, and their edits come back converted.
- Update this add-on before the panels' app (0.48.0): an older add-on does not know the new
  layouts.

## 0.46.10

- An edit saved on a panel no longer replaces a newer layout sent from the designer meanwhile:
  it is refused, and the panel says the layout changed elsewhere and shows the new one.

## 0.46.9

- Each panel's devices are read from its layout once after each change, not again for every
  event from Home Assistant and every camera picture: less work for the hub's processor and disk.
- A camera with no live stream in Home Assistant: its pictures are asked of it twice a second at
  most, which cheap cameras keep up with.
- The cameras' video path on the home network refuses any step out of the stream's own files.

## 0.46.8

- A server set to "its devices only": a device's number typed on a panel goes through, as
  picking it by name does; any other number is still refused.

## 0.46.7

- The add-on's page shows its new version after an update, without clearing the browser:
  its files are under a path named for the version, with no "/static/" in it (Home
  Assistant's service worker kept any such file, whatever its "?v="). They are kept by the
  browser for good, so the page opens faster.

## 0.46.6

- Intercom (audit part 2):
  - A panel's SIP account works through the hub only: not from the network, even with its
    password. A panel unpaired from its own settings loses its account, as from the add-on.
  - A call with no sound for 30 s either way ends (its other end gone, its hang-up lost).
  - Each external server: numbers typed on panels allowed, or its devices only (a PBX with
    outside lines: no calls out from a panel).
  - A door's user or password wrong is said so, not "try again in a moment".
  - A doorbell ringing when Asterisk restarted is told missed in Home Assistant.
- App 0.46.5: no screensaver during a call (the door's video stays on); a call that comes no
  longer waits for the hub's list of devices.

## 0.46.5

- A panel's permissions changed from the panel were refused when a role was at its defaults
  ("access needs guest, user and installer"): a role not sent keeps its permissions. A panel
  or project setting refused is logged.
- App 0.46.4:
  - The permissions save again (every role is sent).
  - "Saved", or why not, shows at the bottom of the settings screen, wherever the page is
    scrolled to; only the hub's reason, not its whole answer.
  - After a PIN, no PIN again until the screensaver, 5 minutes without a touch, or Lock (the
    PIN in memory only; the hub still checks it on each edit). A PIN changed ends it.
  - The guest goes on without a PIN as far as its permissions go (settings, edit mode); a PIN
    button there gives more, the edit kept. The PIN is asked only where the guest may do nothing.
  - The PIN window says "Enter PIN" (the user's PIN is taken too); the security page shows the
    current role, guest included.

## 0.46.4

- A panel gets the states of its layout's devices only, also from a subscription made before
  the layout lost a device.
- Each layout saved is logged: from the panel (by whom) or the designer, its version, rooms
  and devices; a layout refused as invalid too, and a first layout's devices this Home
  Assistant does not have.
- AirPlay: each step of a sender's start is logged with its time (connected, play begins,
  the panel told, the panel asks for the sound, the first sound sent), to find where a slow
  start loses its time. What plays is still not logged.
- App 0.46.3: a layout with other devices changes the panel's subscription on the same
  connection; cameras, a call and the speaker are no longer cut. The address of a sound to
  play is no longer logged, its server only (it may carry a token).

## 0.46.3

- The add-on's log no longer has a line for every request (the add-on page asking every few
  seconds, a camera's video in small parts): what the hub itself logs shows again.
- App 0.46.2: a hub that lost a panel's layout (the add-on reinstalled) gets the panel's copy
  back, checked like any edit; refused (no permission without a PIN), the copy stays on the
  panel and goes with the next edit saved with a PIN. Only a layout from another hub (a panel
  moved to another Home Assistant) gives way to an empty start.

## 0.46.2

- The designer sends a panel with no rooms (my dashboard only); it refused with "No rooms.".

## 0.46.1

- A panel's layout may have no rooms (my dashboard only): a new panel's first save was refused
  ("pages should be non-empty"). App 0.46.1: its empty start is version 1 (0 was refused).

## 0.46.0

- Security review, part 1 (docs/audit-1-connection.md). The hub is the last guard:
  - No role grants or takes away a permission it does not hold itself; the installer PIN is
    changed by the installer only (on the panel and for the project).
  - Panels no longer read Home Assistant's registries directly (rooms, devices and entities
    come through the catalog, with the rooms or devices permission).
  - A panel calls only the services its cards use, for each kind of device (no
    camera.snapshot, media_player.join and the like).
  - A layout takes only devices this Home Assistant has: a panel's first layout keeps those
    alone and is checked as an edit of an empty one; a device added later that Home Assistant
    does not have is refused (one that left Home Assistant since stays).
  - A message a panel sends that cannot be read, or a command that fails in the hub, no longer
    closes the panel's connection (its cameras and call go on).
- App 0.46.0: a panel no longer sends its own layout to a hub that has none (a panel moved
  from another Home Assistant starts empty), keeps its connection when one subscription
  fails, logs no states on release builds, never falls back to plain http for an address on
  the internet, waits through network errors while pairing, and checks PINs off the main
  thread.

## 0.45.0

- AirPlay: a panel can be an AirPlay speaker named after it, for iPhones, iPads and Macs on
  the home network (Project -> AirPlay, or on the panel: Settings -> This panel). Off until
  turned on, with an optional AirPlay password for each panel. shairport-sync runs for it in
  the add-on as an unprivileged user, announced by avahi on the home network's interfaces only;
  its sound goes to the panel with a token made for each session. The panel's media_player in
  Home Assistant (integration 0.6.0) shows it: source AirPlay, title, artist, album and cover;
  nothing of it is logged or kept on disk. Home Assistant's own sounds come first: playing,
  stopping or pausing from Home Assistant ends the AirPlay session; an announcement lowers it.
  For now panels on the home network only (app 0.45.0).

## 0.44.0

- Intercom: a door or device may have a sub stream besides its camera (a doorbell's light
  stream, such as Dahua's sub stream in Home Assistant). On a call the panel (app 0.44.0)
  shows it first, starts the main one under it, and fades to the main one once its video
  comes; if the main one gives none, the sub stream stays.

## 0.43.1

- Intercom page: each door, server and device folds to one line (its name, state, number;
  a server's count of devices), opened to edit; the add forms fold too. Those opened stay
  open after a save, and in this browser.

## 0.43.0

- Intercom: external SIP servers have their own list. A server (Dahua VTO, Akuvox, a PBX...)
  is set up once (its address, the monitor account and password), and its devices under it by
  number: door stations, doorbells, monitors, phones, each with its camera, opening, and the
  panels it rings. A call from the server is named by the number it comes from; one from a
  number not set up rings every panel. Doors that register with the add-on are listed under
  its own SIP server.
- With several servers, the one that numbers typed on a panel go through is chosen.
- Each server is a device in Home Assistant with a Link sensor (integration 0.5.0).
- Doors set up as "has its own SIP server" before this version are not carried over: add the
  server and its devices again.

## 0.42.1

- Intercom: a door whose monitor account has a # (Dahua's second monitor, "9901#2") was left
  out by Asterisk, so calls through it were "not found". Its account now goes in the call
  from the dialplan. A door or panel Asterisk leaves out is now said plainly in the log.

## 0.42.0

- Intercom, B5 (app 0.42.0, integration 0.4.0): doors in Home Assistant. Each door, and each
  of the project's other devices that is a doorbell, is a device there with its Doorbell
  (an event: rang, answered and by which panel, missed, opened and by whom and how), for
  automations such as a notification with the door's camera. Heard from Asterisk itself
  (its manager, on this machine only), even when no panel is connected.
- An Open button in Home Assistant for each door that opens without a call (its own address,
  a device of Home Assistant's).
- Each panel's call in Home Assistant: idle, ringing, calling, in a call (and with whom).
- A door that refuses to open (as within its time between openings) now says so on the panel.
- The call screen shows the door camera's picture at once, fetched as the call comes, until
  its live video starts; the panel's log tells how long the first picture took, and by which way.

## 0.41.0

- Intercom, B4 (app 0.41.0): doors open from the panels. Each door, and each of the
  project's other devices, opens by a code sent during the call (DTMF, by SIP INFO), by its
  own address (Dahua's accessControl.cgi: Digest or Basic sign-in; its password stays in the
  add-on), or by a device of Home Assistant's (a lock, switch, script, button, cover). An
  Open button on the call, and beside the doors in the panel's call list.
- A camera of Home Assistant's for each door and device, shown on the panel while it rings
  and during the call (the panel may watch it even when it is not on its dashboard).
- Other devices: monitors, doorbells or phones on a door's own SIP server, with a name, a
  number, the door they go through, a camera and an opening. The panels call them by name,
  and a call from one shows its name and camera. A door's call tells the panel which door it
  is (X-Wallpanel-Door); a door with its own server now passes the caller's number on.

## 0.40.0

- Intercom: a call's sound without a VPN (app 0.40.0). A panel that cannot reach this
  machine (remote, through Home Assistant's address or Nabu Casa) now has its calls' sound
  carried by the hub inside its own connection, as G.711, instead of WebRTC. The panel sees
  for itself which way works (Asterisk's SIP port answers on one of this machine's
  addresses, or not) and tells the hub, which rings it on the matching endpoint.

## 0.39.1

- Intercom: a door's call is answered with one codec. A phone calling through the door's
  own server (a Dahua VTO) was told of several, sent an UPDATE to keep one, was refused
  (481) by the server and ended the call on answer.

## 0.39.0

- Intercom: panels call too (app 0.39.0): a call button in the top bar opens the doors
  registered here and the other panels, and a keypad. A number goes through the first door
  with its own SIP server (its other monitors, the door station itself), as its indoor
  monitor; 600 is the echo test. Panels' calls carry their names.

## 0.38.2

- Intercom: doors' calls without session timers (some door stations end a call that
  requires them); panels' calls no longer offer HA's and Docker's own addresses.

## 0.38.1

- Intercom: each call's steps in the add-on's log, and a "SIP log" switch (every SIP message,
  to find why a door's call fails).

## 0.38.0

- Intercom, B2: panels ring. Each panel gets its own account the first time it connects
  with the intercom on (app 0.38.0); its SIP goes inside its connection to the add-on, so
  it works through Home Assistant's address too. A door's call rings its panels (all, or
  those ticked), for 30 s; the first to answer takes it, with sound both ways.
- A door with its own SIP server (Dahua VTO, Akuvox...): the add-on registers there as one
  of its indoor monitors (its address, an account made in the door's pages, its password),
  and the door's calls to that account ring the panels. Its own monitors keep working.
- Project, Intercom: each door's way, the panels it rings, and the panels ready to ring.

## 0.37.1

- Intercom: Asterisk stopped at once ("modules.conf invalid or missing"): its directories were
  written as a template, which Asterisk ignores, so it looked for its configuration in an empty
  /etc/asterisk.

## 0.37.0

- Intercom, first step (docs/speaker-intercom-plan.md, B1): the add-on runs Asterisk. Under
  Project → Intercom, turn it on and add doors: each gets a SIP account (user name and a
  random password) for a door station, or a phone with a SIP app for a test. Calling 600
  from a door answers with an echo, to check the sound's way. Panels ringing comes next.
- New option `sip_port` (default 5060); calls' audio uses UDP 10000-10199. The add-on is on
  the host's network: both are open on Home Assistant's address.

## 0.36.2

- Panel app 0.37.2: an announcement whose sound stops going on is ended after 15 s; it left
  the panel "playing" for ever, the music lowered, and Pause, the volume and Mute seemed to
  do nothing. Pause also stops an announcement.
- The add-on's log shows each panel speaker's state as it changes, with the commands.

## 0.36.1

- Integration 0.3.1: playing a sound on a panel failed (a wrong argument for HA's address of
  its own sounds).
- Each command to a panel's speaker is in the add-on's log.
- Panel app 0.37.1: Play with nothing to play no longer stops another app's music.

## 0.36.0

- Panels as speakers in Home Assistant (panel app 0.37.0, companion integration 0.3.0):
  each paired panel is a device with a media_player (TTS, HA's media and radio, any sound
  address; play, pause, stop, volume, mute; announcements lower the music while they speak)
  and a "Sound output" select (automatic, the panel's speaker, USB-C, Bluetooth).
- The integration links to the add-on at /api/integration with a secret the add-on makes and
  hands over in its Supervisor discovery; without it nothing is answered. Shown under
  Project → General for setting the integration up by hand. Restart Home Assistant once
  after updating, for the new integration.
- HA's own sounds reach panels on the add-on's network through the hub (/api/media/<token>,
  for the sounds handed out only); panels through HA's address fetch them from HA.

## 0.35.0

- Free card sizes (panel app 0.36.0): cameras, Android widgets and room pictures take any
  width and height up to the 6x4 grid, set cell by cell in the designer and on the panel.
- A camera card's "Tap to enlarge" option: off, a tap on it does nothing.

## 0.34.0

- Camera video (panel app 0.34.0): live cameras play as real video. On the home network over
  WebRTC through HA's go2rtc (the lowest delay); else, or when that fails, as HLS from HA's
  stream; pictures one after the other stay the last resort. A panel may ask HA for the video
  of its own cameras only (camera/stream, camera/webrtc/*).
- The hub passes HA's HLS video on to panels on its network (/api/hls/...); panels connected
  through HA's address fetch it from HA itself.

## 0.33.2

- A camera HA gives no live stream for (HA's ffmpeg failing on its RTSP, the stream staying
  silent) is shown live from its pictures, one after the other, as fast as the camera gives
  them, at the size the panel shows (panel app 0.33.3).

## 0.33.1

- Live cameras: the hub reads the pictures out of HA's stream itself. HA's stream names a
  part boundary it does not write, so no frame got through before.

## 0.33.0

- Camera cards (panel app 0.33.0): HA's cameras can be added like any device, in two shapes,
  a picture every few seconds or live; a tap on the panel shows the camera live on the whole
  screen. The hub fetches the pictures from Home Assistant (the panels have no HA token), for
  the cameras of each panel's own layout only, at most 4 live at once per panel.
- The designer shows each camera card with the camera's picture.

## 0.32.2

- The designer opens a panel on my dashboard, as the panel does, not on its first room.

## 0.32.1

- The designer stays where it was scrolled when a card is added, dropped or moved.
- The add palette: its lists in one column (rooms over their devices, which fill the rest),
  its tabs in one row without a scrollbar.
- A screen's label sits on the line between screens, over no cell.

## 0.32.0

- An add palette beside the panel in the designer: the rooms, devices, room cards, apps and
  widgets lists, each row dragged onto an empty cell (or tapped: the first free one), to set
  up a page quickly. Hidden on narrow windows; + in a cell still opens the add window.
- Choices as on the panel: a few in a joined bar; more folded to the chosen one, opening to a
  list with a search when long (the panel's place, sources, floors, device types, apps).
- Square switches for the permissions; the last rounded corners squared.
- Card ids in use count my dashboard's too.

## 0.31.0

- The project edited from a panel with the project permission (docs/parity.md 4b), through
  wallpanel/project/get, update and pin: its name, the widgets' sources (with what each can
  be in HA) and its PINs (hashed in the hub). Every panel gets them at once.
- Panel app 0.29.0: a "Project" page in the settings for it.

## 0.30.0

- A panel edits its own settings with the panel permission (docs/parity.md 4a), through
  wallpanel/panel/get, update, pin and unpair: its name and place, the return time from
  other apps, the allowed apps, each role's permissions (no role takes the panel permission
  from itself there), its own PINs (hashed in the hub), and unpairing.
- Panel app 0.28.0: a "This panel" page in the settings for all of it, saved at once.

## 0.29.0

- Spanish (es) as a panel language, in the panel's settings and the add-on's.
- Panel app 0.27.0: the panel in Spanish too (all its text).

## 0.28.2

- The old advanced editor (/editor) is removed: the designer does all it did.

## 0.28.1

- Numbers in the add-on's fields always in 0-9: a number field showed the system's digits
  (Arabic-Indic on an Arabic system) whatever the page's language. Digits typed on an
  Arabic keyboard become 0-9.

## 0.28.0

- The add-on's pages in English (the default), Arabic, French and Spanish, picked in their
  header and kept in the browser (static/i18n.js). Arabic pages read right to left.

## 0.27.1

- The designer catches up with the panel's + window: room cards (a room's picture or its
  details) on my dashboard or a room, drawn as on the panel; HA devices with no card yet
  listed greyed as "coming soon"; every card added by hand at its smallest size, then its
  settings. A device's card is moved to another room from its sheet. A room card whose room
  is gone is flagged before sending.

## 0.27.0

- The designer's Design tab works as the panel: the page's name with ▾ opens the rooms
  menu (floors as tabs, rooms as cards with HA's pictures), ⌂ my dashboard. Rooms are
  dragged to any cell or onto another (swap), added from + in an empty cell (from HA, a
  whole floor, an empty room, or a room of another floor shown there too), and set from
  their pencil (name, icon, picture or details card, size, floor, off this floor, delete).
  Floors added (HA's not shown, or a new one), named for this panel or all, and deleted.
- An empty screen after the last on every page, as on the panel in edit mode.
- Sizes named by number (2×1).
- A panel that only reports its model (an emulator) is named "Panel N" when it asks to pair.

## 0.26.0

- A room shown on more than one floor of a panel's rooms menu (layout page `also`: the other
  floors, each with the room's card there), with the rooms permission. The same room, not a copy.
- Panel app 0.26.0: + in a floor's tab also lists the panel's rooms on other floors, shown
  there too; such a room's pencil sets its card on that floor or takes it off that floor only.
  Deleting a floor keeps a room shown on another floor there.

## 0.25.0

- Floors added from the panel: layout `floors` lists the floors a panel's rooms menu shows
  even with no room on them (rooms permission). A floor not in HA is named on the panel
  (`wp_` id, this panel or all panels) and comes after HA's floors, with no area.
- Panel app 0.25.0: + after the floor tabs in edit mode adds one of HA's floors (empty or
  with its rooms) or a new floor; a floor's pencil deletes it from the panel with its rooms.

## 0.24.0

- A room's place in the rooms menu (layout page `tile.pos`): rooms are placed freely in their
  floor's grid on a panel, as cards are on a page.
- Panel app 0.24.0: the edit bar is one line as high as the top bar (the hint in its middle),
  so the grid keeps its 4 rows while editing; flat Cancel and Done; rooms moved to any cell
  of the rooms menu, and added from + in an empty cell; a card or a room picked to add shows
  its settings first, added with Add, in the cell touched (sizes that do not fit there
  greyed); cards added by hand start at 1x1.

## 0.23.0

- A room's card in the panel's rooms menu (layout page `tile`): picture or details, and its
  size; by default its picture at 2x1. Changed from the panel with the rooms permission.
- The room picture card (room.card) also comes in 1x1.
- Panel app 0.23.0: the rooms menu shows each room as a room card (picture at 2x1 by
  default); in edit mode the room's sheet picks its card in the menu (previews) and size.

## 0.22.0

- Room details card (room.summary, 2x1 by default, or 1x1): the room's picture band, its
  name, lights on of all, covers open of all and its AC. The picture card is room.card;
  each switches to the other.
- A card added by hand starts at its smallest size (the room details card: 2x1), in the
  designer and on the panel.
- Panel app 0.22.0: room cards have a list of their own in + (details or picture); a card's
  shapes show as small pictures of the card; the pencil shows on rooms with a picture.

## 0.21.0

- Room card (room.card, 2x2 or 2x1): one of the panel's rooms with HA's picture of its area,
  its name, how many lights are on and its temperature; a button turns its lights off, a
  touch opens the room. Added on the panel (+ > Room cards) to my dashboard or a room.
- The hub hands panels their rooms' pictures from HA (wallpanel/area/picture); the catalog
  carries each area's picture.
- Panel app 0.21.0: the room card; the rooms menu shows each room's picture in place of its
  icon; pictures are kept on the panel for offline use.

## 0.20.0

- Parity, phase 3: devices from the panel. With the devices permission a panel adds any of
  HA's devices to any room or to my dashboard, removes device cards and moves them to
  another room; the hub accepts it.
- A room's floor on a panel (layout `floor`): a room added in a floor's tab stays there,
  whatever its floor in HA; changed from the panel (rooms) or the designer's room settings.
- HA's devices with no card yet (media players, cameras, alarms...) are listed as coming soon.
- Panel app 0.20.0: + lists every device in HA by room ("No room" for the rest), the coming
  ones greyed; a device card can be removed or moved to another room; rooms keep the floor
  they were added in, and their sheet changes it; "Empty room" in Add rooms.

## 0.19.1

- Fix: rooms added on a panel came without devices ("0 devices"): the panel read HA's
  states through the hub, which keeps them to the panel's own entities. The panel now asks
  the hub for HA's rooms and devices (wallpanel/catalog/get, rooms or devices permission).
- Panel app 0.19.3: reads them from the hub.

## 0.19.0

- Floors get a name and an icon of their own on a panel, or for all panels: HA's (or an
  icon by level) where none is given; nothing changes in HA. Set from the panel (rooms
  permission for this panel, project for all panels).
- The panels get each floor's icon from HA.
- Panel app 0.19.0: floor tabs show their icon; in edit mode a pencil on each opens its
  name and icon ("This panel" / "Copy to all panels"). The edit bar keeps the page name
  where it is, with Cancel and Done at the end, and no home button. The pencil shows in
  the rooms menu too, editing the rooms there.

## 0.18.0

- Parity, phase 2: rooms from the panel. With the rooms permission a panel adds rooms
  (with their devices), removes them and changes their name and icon; the hub accepts it.
  A device added to a room already there still waits for phase 3.
- The permissions page no longer says rooms and devices are edited in the add-on only.
- Panel app 0.18.0: in edit mode the rooms menu (the page name) is where rooms are edited:
  long-press and drag to move one, the pencil for its name, icon and removal, + to add HA's
  rooms by floor or a whole floor. The rooms drawer is gone; home is beside Cancel.

## 0.17.1

- "Apply to all panels" is now "Copy to all panels" (نسخ إلى كل الشاشات), in the add-on and the
  panel app 0.17.1.

## 0.17.0

- Parity, phase 1 (docs/parity.md): whoever has the permission will edit anything from the
  panel itself.
- Four new permissions, on for the installer by default and restrictable per panel:
  rooms, devices, panel, project. They take effect as the panel gains those edits.
- Each panel says its type when it pairs: Android 11", Android 4", ESP32 4", phone. Shown in
  the panel's settings; panels paired before are Android 11".
- English is the default language.
- "Apply to all panels": a panel's display settings become the project's and replace every
  panel's own, from the add-on (panel settings) or from the panel (project permission,
  online only).
- Panel app 0.17.0: sends its type; English by default (the demo too); "Apply to all
  panels" in its display page.

## 0.16.1

- Designer: "+ غرفة" lists HA's areas by floor, with "+ الطابق كاملاً" to add every room
  of a floor (with its devices) at once. The rooms list shows each room's floor.
- Panel app 0.16.2: settings leave the rooms menu for ⚙ in the top bar, shown while the
  menu is open (beside ⌂).

## 0.16.0

- The panels get Home Assistant's floors with their areas (read when the add-on starts,
  every 10 minutes and when the designer opens; sent only when they change).
- Panel app 0.16.0: the page name in the top bar opens the rooms menu over the grid:
  a large tile per room, a tab per floor (when the rooms are on more than one), home at
  the end of the tabs and settings as the last tile. The drawer stays for edit mode only.

## 0.15.0

- The panel's grid has 6 columns on an 11" screen (was 5): halves and thirds, no odd cell
  left beside wide cards. The designer's preview follows. Cards keep their places; the
  sixth column starts empty.
- A home page title per panel or for the project (settings: "عنوان الصفحة الرئيسية"),
  also set from the panel's display page; blank shows "My dashboard".
- Panel app 0.15.0: the rooms move to a drawer opened from the menu, so the grid has the
  whole width. The top bar: menu and page name; clock, date and weather; edit (as the
  PIN's role allows) and apps.

## 0.14.2

- A panel may ask HA to read its own devices again (`homeassistant.update_entity`), so a
  command whose state did not change is still confirmed, and each page shown is read
  again (at most once a minute per device).
- `get_states` from a panel returns that panel's entities only: smaller and private.
- Panel app 0.14.1: a command already as asked is done at once; no answer after a second
  reads the device again; every page shown takes HA's state again.

## 0.14.1

- Dragging a wide card onto the empty cell beside it slides it over (it still covers that
  cell) instead of refusing; a card dropped near the edge slides back to fit. Panel app
  0.13.2 does the same.

## 0.14.0

- One add window for +, as in ETS: a list per kind (rooms, devices, apps, widgets) beside
  the results, with a search and filters fitting each list (device kind, room, controls
  or with sensors, built-in or Android widgets). Rooms show their devices side by side,
  with "add all". Apps can now be added from the designer.
- The add-on's look follows ETS: square corners, flat buttons, lists in ruled rows with a
  bar on the chosen item. Colours and the panel preview are unchanged.
- Panel app 0.13.0: the same add window on the panel.

## 0.13.1

- Simpler: allowing an app allows its widgets. The separate list of allowed Android
  widgets is gone; + offers the widgets of the panel's allowed apps.
- Panel app 0.12.2: Android widgets fill their card with square corners, whatever the app
  drew.

## 0.13.0

- Android widgets: the panel reports the widgets its installed apps offer (music,
  cameras...). Allow them per panel in Settings > Allowed Android widgets, then add them
  with + in the designer or on the panel (same permissions as apps and widgets).
- The panel binds each widget itself: Android asks once, then the widget's own setup if
  it has one. Removing the card frees it.
- Card sizes 3x2 and 4x2, for Android widgets. Panel app 0.12.0.

## 0.12.1

- My dashboard: an app card already there no longer blocks saving when its app has
  since been taken off the allowed list; only apps added now must be allowed.
- Widget sources list only matching sensors (a temperature; a power in W or kW), with
  their current reading.

## 0.12.0

- Built-in widgets: weather, outdoor temperature and power now. Their sources are set
  once in Project > Widgets; a widget added from the panel or the designer reads from
  there and adds no new device.
- New permission "add apps and widgets" (user and installer by default): on the panel,
  + in an empty cell of a room adds an allowed app or a widget, and the card's sheet
  removes it. Devices are still added in the add-on only.
- Widgets are left out for older panel apps. Panel app 0.11.0.

## 0.11.1

- A new permission is on by default for panels whose permissions were saved before it
  existed (my dashboard was missing on them). Saving the permissions now records which
  ones the add-on offered, so what is switched off on purpose stays off.

## 0.11.0

- My dashboard: first in the designer's sidebar, with free placement like the rooms.
  Until it is changed it shows the clock, then the panel's scenes.
- The clock is a card of the panel itself (widget.clock): move it, remove it, add it
  back with "+".
- New permission "customize my dashboard" (user and installer by default): on the
  panel the dashboard takes only devices already in its rooms, scenes and allowed apps.
  Panel app 0.10.0.

## 0.10.1

- Updates now show at once: the page is never kept by the browser and its scripts carry
  the add-on version, so an update no longer needs the add-on removed and added again.

## 0.10.0

- Free placement on Android panels: a card can sit in any cell, with gaps. Drag it to
  an empty cell to put it there, or onto another card to swap them; "+" works in every
  empty cell. Cards keep their place (new "pos" field); cards without one fill in order.
- Each panel knows its type (Android panel, ESP32, phone), sent by its own app when it
  pairs; shown in the panel's settings. Existing panels are Android panels.
- Moving a card on the panel needs the reorder permission. Panel app 0.9.0.

## 0.9.1

- The installer may reorder cards and rooms on the panel by default (edit mode, panel
  app 0.8.2). The user still may not unless the installer allows it. Panels whose
  permissions were saved in the add-on keep what was saved.

## 0.9.0

- Allowed apps per panel (panel → settings): picked from the apps installed on the
  panel, which it reports when it connects, or typed by package name, each with its
  own return time. Panel app 0.7.0 shows them in an "Apps" page.

## 0.8.2

- Display settings changed on the panel no longer wait for the hub: the panel applies
  them at once, even offline, and sends them when connected. The hub stores them
  without a second check (the panel already checked the PIN). Panel app 0.6.2.

## 0.8.1

- Theme, language and screensaver can be changed on the panel itself (display
  permission). They are stored as that panel's own settings and show here too.
- Needs the panel app 0.6.1.

## 0.8.0

- Permissions now choose which pages of the panel's settings each role sees:
  connection, display (or brightness only), system buttons. Cards and apps follow
  their existing permissions. The older "local settings" permission means all four.
- Needs the panel app 0.6.0 for the new settings pages.

## 0.7.2

- Back to the 0.7.0 designer (0.7.1 is withdrawn). A higher version number so Home
  Assistant offers the update.

## 0.7.0

- New main page, the panel designer: each panel is shown as it looks on the wall (rooms on
  the side, the 5x4 grid, light or dark). Tap + to add a device, tap a card to change its
  shape, size, name and icon in plain words, drag cards and rooms to move them.
- Each panel has three tabs: Design, Settings, Permissions.
- New panels are set up in three steps: approve the code, pick the name and rooms, send.
- Project → Device types: set once what each device is (garage, curtain, window, outlet,
  heater...), and its name and icon; every panel shows it that way (app 0.5.0).
- Fix: the 2x2 size added in 0.6.3 went to the switch card instead of the button-only
  shutter card.
- The previous editor stays available as "Advanced editor".

## 0.6.3

- A shutter card with buttons (cover.buttons) can also be 2x2: it shows the shutter dial (app 0.4.18).

## 0.6.2

- An on/off light card (light.toggle) can also be 2x2: it shows the light dial (app 0.4.8).

## 0.6.1

- Light is the default theme for panels without their own setting (app 0.4.0 has the
  new wall-keypad look: fixed grid of cells, line icons, dashboard and rooms in the sidebar).

## 0.6.0

- **Project** tab: project name, installer PIN, user PIN, default language, theme,
  screensaver and return time for all panels. PINs are stored and sent as PBKDF2 hashes;
  the panel checks them offline.
- Per-panel **settings**: display overrides (blank = project's), a PIN for this panel
  only, and access per role (no PIN / user PIN / installer PIN): control, apps, edit
  cards, reorder, local settings.
- The hub enforces it: an edit saved from a panel is checked against the PIN's role.
  Adding or removing entities, cards, pages or rooms from a panel is always refused.
- Panels receive their configuration live (`wallpanel/config/subscribe`); language,
  theme and screensaver moved out of the layout into it (migrated automatically).
- New panels on the LAN announce themselves and request pairing on their own; they
  appear in the pairing list as soon as they are switched on.
- A warning shows until an installer PIN is set.

## 0.5.0

- Layout format v2: pages of **cards**. A card has a type from the card registry
  (`light.toggle`, `light.dimmer`, `cover.position`, `climate.thermostat`, `scene.bar`...),
  one or more entities, a size (1x1, 2x1, 2x2) and options. The hub checks every card
  against the registry on save.
- Stored layouts and drafts are migrated automatically; nothing is lost. Panels running
  an older app keep receiving the previous format until they are updated.
- Editor: choose a card's shape and size, edit its options; the preview shows the size.
- Project and panel configuration documents (PIN, access, apps, display defaults) are
  defined and stored; their management page comes in the next version.

## 0.4.0

- Editor: filter the building by entity type (lights, switches, covers, climate, fans,
  locks, scenes, scripts, buttons, sensors), remembered in the browser.
- Panels have a location (an HA area). They show inside their room in the building tree;
  click one to open it, drop an entity or a room on it to add it there. An entity lands
  on the page of its own room, created if missing.

## 0.3.0

- Layout editor in the Wall Panels page, ETS style: HA building (floors → areas →
  entities) | pages | page preview | properties, plus a message pane.
- Drag and drop: an entity or a whole area onto the preview, an area or a floor onto
  the pages list (one page per area), a page onto another panel's tab to copy it.
- "Used in" marker per entity and an "unused only" filter.
- Changes are kept as a draft until **Send to panel**; a conflict warning appears if the
  panel's layout was edited on the panel in the meantime. Undo/redo (Ctrl+Z / Ctrl+Y).
- SortableJS 1.15.6 (MIT) bundled, so the editor works without internet.

## 0.2.0

- Remote panels: the add-on installs a companion integration that opens
  `/api/wall_panel_hub/` on Home Assistant's own address (local, Nabu Casa, Cloudflare
  tunnel...). Panels on other networks pair and connect through it.
- After the first start, restart Home Assistant and accept **Wall Panel Hub** under
  Settings → Devices & services → Discovered.

## 0.1.2

- Fix: the add-on started in developer mode inside Home Assistant (the Supervisor
  token is now read where s6-overlay keeps it), so the page and the gateway were refused.

## 0.1.1

- Fix: the Wall Panels page was refused on installs where ingress requests come from
  another address of Home Assistant's internal network.

## 0.1.0

- Secure gateway between wall panels and Home Assistant: panels never hold an HA token,
  and may only control the entities in their own layout.
- Pairing with a 6-digit code approved from the Wall Panels sidebar page; one-click revoke.
- Per-panel layouts, validated and versioned, pushed to the panel on every change.
- mDNS announcement (`_wallpanel-hub._tcp`) so panels find the hub on the LAN.
