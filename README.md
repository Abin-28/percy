# Percy

Percy is an email assistant for university staff. Users forward their mail to Percy's mailbox.
Percy sorts every mail, sends urgent ones to the user's phone at once, and summarises the rest in
a digest at the times the user has chosen. It can also add dates to Google Calendar and arrange
meetings.

MAI Project Module, WS 26/27. Team: Abin, Harshavardini, Anshu.
Supervisor: Prof. Dr. Ivan P. Yamshchikov.

For now everything runs on Gmail, because we have no access to the THWS Outlook system. Use test
accounts and test mail only.

## How it works

```
User's Gmail --forwards--> Percy's Gmail --> worker.py --> llm.py (urgent / action / fyi / noise)
                                                 |
          +------------------+-------------------+------------------+
          |                  |                                      |
      alerts.py          digest.py                             meetings.py
   urgent: at once    at the chosen times            dates to Google Calendar, voting links
          |                  |
          +---- notify.py ---+--> Telegram, WhatsApp or email

Website (web.py): homepage --> email with a secret link --> settings page
```

1. `python run.py invite` emails the homepage link to staff members.
2. The user enters an email address. New and existing users get their personal link by email.
3. The user forwards mail to Percy's address. All users share this one address. Percy finds out
   whose mail it is from the forwarding headers, or from the sender if a mail was forwarded by hand.
4. Every minute Percy reads new mail (up to 100 at a time) and handles it.

## Files

| File | Job |
|---|---|
| `run.py` | Starts Percy; also `check` and `invite` |
| `percy/config.py` | Settings from the `.env` file |
| `percy/database.py` | SQLite tables and helpers |
| `percy/users.py` | Users and their secret links |
| `percy/mailbox.py` | Reads Gmail (IMAP) |
| `percy/attachments.py` | Reads attached PDF, Word, Excel, PowerPoint, CSV and picture files |
| `percy/mailer.py` | Sends mail (SMTP) |
| `percy/llm.py` | Prompts and answers of the local model |
| `percy/dates.py` | Turns words such as "next Friday, 2 pm" into a date and time |
| `percy/worker.py` | The background loop that connects everything |
| `percy/alerts.py` | Urgent alerts and quiet hours |
| `percy/digest.py` | Digests |
| `percy/notify.py` | Sends messages by Telegram, WhatsApp or email |
| `percy/telegram_bot.py` | Reacts to Start and to the approval buttons |
| `percy/google_calendar.py` | Free times and new events |
| `percy/meetings.py` | Calendar entries, meeting requests, free times |
| `percy/polls.py` | Voting, approval, booking, invitations |
| `percy/approvals.py` | Saves the user's yes or no |
| `percy/web.py`, `templates/`, `static/` | The website |
| `evaluation/` | Tests a model and compares the results |
| `training/` | Trains `qwen3:1.7b` with LoRA |
| `dataset/` | 1,120 labelled mails for training and testing |
| `tests/` | Automatic tests |

## How a meeting is arranged

Example: a student writes to the professor "Could we meet about my thesis?" and puts a colleague in Cc.

1. Percy finds up to six free times in the professor's calendar: one in the morning and one in the
   afternoon per day.
2. The student and the colleague each get their own voting link. Percy only invites people whose address
   is in From, To or Cc. A name in the text is not enough.
3. The vote ends when everybody has voted. People in Cc have 24 hours after all others have voted. After
   48 hours the vote ends in any case.
4. The time with the most votes wins. In a tie, the choice of the sender wins.
5. Percy asks the professor for **approval**, with buttons in Telegram or with a link. If the professor
   does not answer within 24 hours, Percy books the meeting. If the professor declines, the others get
   an email.
6. Percy adds the meeting to the professor's calendar and sends an invitation to everybody else.

If all people use Percy with a connected calendar, there is no vote: Percy takes the first time at which
all are free and only asks for the approval. Urgent mails never start a poll.

## Setup guide

Follow parts 1 to 8 in order. They take about an hour. Only WhatsApp (part 9) is optional.

You need three email addresses:

| Role | Example | What it is for |
|---|---|---|
| Percy | `percy.thws.test@gmail.com` | A new Gmail account that belongs to Percy |
| Professor | a second Gmail account | The test user who forwards mail to Percy |
| Sender | any address | Sends the test mails to the professor |

> **For the team:** only one person may run Percy with the same Gmail account and Telegram bot at
> the same time. Two running copies would both handle every mail and take each other's Telegram
> messages. To run your own copy, create your own Percy Gmail account and your own bot.

### 1. Percy's Gmail account

1. Create a new Gmail account. Do not use a private one.
2. Signed in as Percy, open https://myaccount.google.com/signinoptions/twosv and turn on
   **2-Step Verification**. Finish all steps until the page says that it is on.
3. Open https://myaccount.google.com/apppasswords, enter the name `Percy`, and click **Create**.
4. Copy the 16 letters. Google shows them only once, but you can always create new ones.

An app password is a separate password for one program. Percy uses it to read and send mail, so your
normal Google password is never in our code.

*"The setting you are looking for is not available"?* 2-Step Verification is not completely on yet,
or it only uses a passkey or security key. Add a phone number or an authenticator app, sign out and
in again, and open the page again.

### 2. Telegram bot

1. In Telegram, search for **@BotFather** (with the blue tick) and press **Start**.
2. Send `/newbot`.
3. Enter a name, for example `Percy`, and then a username that ends in `bot`, for example
   `percy_thws_bot`.
4. Copy the long token that BotFather sends you.

### 3. Install the programs

1. Install Python 3.10 or newer from https://www.python.org/downloads.
2. Install Ollama from https://ollama.com/download and open it.
3. Open a terminal in the project folder: open the folder in File Explorer, click the address bar,
   type `cmd` and press Enter. The terminal in VS Code works too.
4. Run these commands one by one:

```
python --version
python -m pip install -r requirements.txt
ollama pull qwen3:1.7b
```

### 4. The .env file

The `.env` file holds the passwords. It is never uploaded to GitHub, so everybody creates their own:

```
copy .env.example .env
notepad .env
```

Fill in these four lines, leave the rest as it is, and save:

```
PERCY_EMAIL=percy.thws.test@gmail.com
PERCY_APP_PASSWORD=the 16 letters from part 1
TELEGRAM_BOT_TOKEN=the token from part 2
TELEGRAM_BOT_NAME=percy_thws_bot
```

`TELEGRAM_BOT_NAME` is the username, not the display name. Never send this file, or a screenshot of
it, to anybody.

### 5. Check and start

```
python run.py check
```

The first four lines must say OK. Google Calendar follows in part 8, and WhatsApp is optional:

```
[ OK ] Read Percy's Gmail
[ OK ] Send with Percy's Gmail
[ OK ] Language model qwen3:1.7b
[ OK ] Telegram bot
[ -- ] WhatsApp (Twilio): not configured
[ -- ] Google Calendar key: not configured
```

A yellow warning about `ARC4` is harmless. Now start Percy and keep the window open:

```
python run.py
```

Percy is running if the window says `Percy checks for new mail every 60 seconds` and
http://127.0.0.1:8000 opens in the browser. `Ctrl+C` stops it. Restart Percy after every change to
the code or to `.env`.

On its very first start, Percy ignores the mail that is already in its inbox. Wait about a minute
before you continue.

### 6. Sign up the professor

1. Open http://127.0.0.1:8000, enter the professor's address, and click **Send me my link**.
2. Open the link in the email "Set up Percy" on the same computer. Look in the spam folder if the
   email is not there.
3. The setup has five steps: **Forward email, Digest times, What is urgent, Notifications, Calendar**.
   Go through them with **Continue** and click **Save settings** at the end. Leave the calendar boxes
   empty for now. Later, the same link shows all settings as tiles, each with a **Change** button.
4. In **Notifications**, choose **Telegram**, click **Open the bot** and press **Start**. "Percy is
   connected" arrives within a minute. Until then, Percy writes by email.
5. In **Forward email**, click **Show me how** and follow the guide with pictures. In short:
   1. In the professor's Gmail, click the **gear icon > See all settings > Forwarding and POP/IMAP**.
   2. Click **Add a forwarding address** and enter Percy's address.
   3. Percy sends an email with Google's confirmation link. Open it and click **Confirm**. This only
      gives the permission.
   4. Open the same settings again, select **Forward a copy of incoming mail to** Percy, and click
      **Save Changes**. This switches the forwarding on.

Gmail now shows a bar that says "You are forwarding your email to ...". Only new mail is forwarded.

**Choosing senders.** There are two ways, and a user needs at most one of them:

- *Read only these senders* on Percy's settings page is easy. The other mail still arrives in
  Percy's Gmail, but Percy skips it.
- A *Gmail filter* is more private, because the other mail never leaves the user's account.

### 7. Test it

Send these mails from the third address to the professor. Percy looks for new mail every minute.

| Subject and text | What should happen |
|---|---|
| **Exam room changed.** The exam in 20 minutes moved to room B2. Students are waiting. | Telegram alert at once |
| **Thesis draft.** Please send me your comments on my draft by next Friday. | Digest: ACTION NEEDED |
| **New library books.** The library has added 40 new e-books to its catalogue. | Digest: FOR YOUR INFORMATION |

The window shows a line such as `Sorted one mail for user 1: urgent` for every mail. To see the
digest soon, set a digest time a few minutes from now on the settings page.

### 8. Google Calendar

Percy uses a "service account", a kind of robot account with its own email address. Users share their
calendar with this address, so Percy never sees their Google password. It costs nothing and needs no
payment details.

**Once, by the person who runs Percy** (signed in with Percy's Gmail account):

1. Open https://console.cloud.google.com and accept the terms. Do **not** click "Start free" or "Try
   for free". The trial is not needed.
2. Create a project: click **Select a project** at the top left, then **New project**. Name it `percy`
   and click **Create**. Click **Select a project** again and choose `percy`.
3. Turn on the calendar: type `Google Calendar API` in the search bar, open it, and click **Enable**.
4. Create the robot account: type `Service Accounts` in the search bar and open it. Click **Create
   service account**, enter the name `percy`, and click **Create and close**. If Google says that the
   ID is too short, enter `percy-thws` as the ID. The optional steps are not needed.
5. Download its key: click the new account in the list, open the tab **Keys**, and click **Add key >
   Create new key > JSON > Create**. A file is downloaded.
6. Rename the file to `google_key.json` and move it into the project folder, next to `run.py`. Windows
   may hide the ending, so check in VS Code that it is not called `google_key.json.json`.
7. Stop Percy with `Ctrl+C` and run `python run.py check`. The last line must say
   `[ OK ] Google Calendar key`. Then start Percy again.

The key works like a password. Never share it. Git ignores it.

**Every user** (here: the professor):

1. On the settings page, open **Calendar**, click **Show me how** and follow the guide with pictures. In
   short:
   1. Open Google Calendar with the same address with which you signed up at Percy.
   2. Under **My calendars**, click the three dots next to your own calendar, then **Settings and
      sharing**.
   3. Under **Share with specific people or groups**, add the address from the guide. It ends in
      `gserviceaccount.com`. Choose **Make changes (see private events as
      free/busy)** and click **Send**. The "See ..." choices are not enough.
2. Click **Check again** in the guide until it says "Percy can open your calendar".
3. Back on the settings page, open **Calendar**, tick both boxes and save.

Then test it:

| Subject and text | What should happen |
|---|---|
| **Faculty board meeting.** The faculty board meets on (a future date) at 14:00 in room H.1.5. | The meeting is in the calendar |
| **Thesis meeting.** Could we meet in the next two weeks to talk about my thesis? | The sender gets a voting link. After the vote, Percy asks the professor for approval |

### 9. WhatsApp (optional)

You do not need this part: the project brief asks for Telegram *or* WhatsApp, and Telegram is free.

Percy uses Twilio for WhatsApp. What works depends on the Twilio account:

| | Limited trial (free, 30 days) | Paid account (at least $20) |
|---|---|---|
| Show that Percy can reach WhatsApp | Yes, with an example text from Twilio | Yes |
| Real alerts and digests | **No**, own texts are refused with error 400 | Yes, but we have not tested it yet |

**Set up the free trial**

1. Sign up at https://www.twilio.com with **Start for free**. Confirm your email address and your mobile
   number. No credit card is needed.
2. Choose **Messaging** and **With code**. As the plan, choose **Limited trial**. "Full access" is
   selected at first, but it is the paid plan.
3. On the start page of the Twilio Console, scroll to **Try it out** and open **Send a WhatsApp
   message**. Read the terms and accept them if you agree.
4. The page shows Twilio's **WhatsApp number** and a **join message**, for example `join twilio-trial`.
   Send this message to this number from your own WhatsApp and wait for the reply.
5. Choose an example message and copy the `ContentSid` from its code example. It starts with `HX`.
6. Go back to the start page. Copy the **Account SID**, then open **API keys & auth tokens** and copy
   the **Auth Token**. The token is a password: never share it.
7. Fill in these lines in `.env`. Write the number without spaces and keep `whatsapp:` in front:

```
TWILIO_ACCOUNT_SID=the Account SID, it starts with AC
TWILIO_AUTH_TOKEN=the Auth Token
TWILIO_WHATSAPP_FROM=whatsapp:+49...
TWILIO_JOIN_CODE=join twilio-trial
TWILIO_EXAMPLE_TEMPLATE=HX...
```

8. Run `python run.py check`. It must say `[ OK ] WhatsApp (Twilio)`.
9. Send the example text to your own number:

```
python run.py whatsapp +49...
```

This shows that the connection works. The text comes from Twilio, not from an email.

There are two numbers: **Twilio's number** sends the messages, and **your number** receives them.

**With a paid account**

Upgrade in the Twilio Console and check whether the WhatsApp number has changed. Restart Percy, choose
**WhatsApp** on the settings page and enter your own number with country code.

- WhatsApp lets Percy write only within 24 hours after the user last wrote to Twilio's number. This is a
  time limit, not a waiting time.
- If WhatsApp refuses a message, Percy sends it by email instead, so no alert is lost.
- If `TWILIO_ACCOUNT_SID` is empty, the settings page does not offer WhatsApp.

### Phones and other testers

http://127.0.0.1:8000 only works on the computer on which Percy runs, and so do the settings and
voting links. For phones and other testers, open a tunnel, for example with
`cloudflared tunnel --url http://127.0.0.1:8000`. Enter its address as `PUBLIC_URL` in `.env` and
restart Percy.

### If something goes wrong

| What you see | What to do |
|---|---|
| Gmail `[FAIL]` | Use the app password, not the normal Gmail password |
| Language model `[FAIL]` | Open Ollama and run `ollama pull qwen3:1.7b` again |
| Telegram `[FAIL]` | Copy the token from BotFather again |
| "Forwarding and POP/IMAP" cannot be found | You are in the settings of the browser. Use the gear icon inside Gmail |
| No button "Add a forwarding address", only an empty text field | Click "Inbox" in Gmail and open the settings again with the gear icon |
| `it was not forwarded by a Percy user` for a forwarded mail | The sign-up address and the forwarding address must be the same |
| Nothing happens after a test mail | Look in Percy's Gmail. If the mail is in spam, mark it as "Not spam". If it is not there at all, the forwarding is off |
| Alerts come by email instead of Telegram | Press Start in the bot through the link on the settings page |
| `it was not forwarded by a Percy user`, for other mail | Normal: somebody wrote to Percy's own address directly, for example Google or Twilio |
| Percy cannot open the calendar | Check that the Google Calendar API is enabled and that the calendar is shared with a "Make changes" permission. Wait a minute and try again |
| The settings link is lost | Enter the address on the homepage. Percy sends the same link again |

## Dataset and evaluation

`dataset/` has 1,120 labelled emails: 756 for training, 115 for validation and 249 for the test. 710 are
real mails from the public Enron archive and 410 are synthetic, 120 of them with an attached file. An AI model
drafted the labels, so the team must check at least the test mails in `label_check.csv`. Details are in
`dataset/README.md`.

```
python -m evaluation.evaluate                      tests the model from the .env file
python -m evaluation.evaluate --model qwen3:4b     tests another model
python -m evaluation.evaluate --limit 20           a quick try with 20 mails
python -m evaluation.compare                       one table with all saved results
```

The scores are shown for all mails, and separately for real, synthetic and attachment mails. The most important number
is **urgent recall**: how many of the urgent mails were found. Every answer is saved in `evaluation/results/`.

## Training with LoRA

LoRA adds a small trained part to a model. We train the smallest model, `qwen3:1.7b`, and compare it with bigger
models that are not trained. The laptop is too small for the training, so it runs on Google Colab (free).

1. Laptop: `python -m training.prepare` creates `training/percy_training.zip`. The test mails are not in it.
2. Browser: open https://colab.research.google.com, choose **File > Upload notebook** and select
   `training/percy_lora.ipynb`. Follow the steps in the notebook. At the end, it downloads `percy-1.7b.gguf`.
3. Laptop: put this file into `training/` and run `python -m training.install`. Ollama then has the model `percy-1.7b`.
4. Laptop: `python -m evaluation.evaluate --model percy-1.7b`, then `python -m evaluation.compare`.

To use the trained model in Percy, set `OLLAMA_MODEL=percy-1.7b` in `.env`.

## Tests

```
python -m pytest
```

The tests use fakes for Gmail, Telegram, Google and the language model.

## Privacy and security

- The language model runs on our own computer. Mail text is not sent to an AI company.
- The text of mails is never stored in the database. Sender, subject and summary are deleted after
  7 days (`KEEP_DAYS`). Users can delete everything on their settings page.
- Once a day, Percy moves forwarded mail that is older than 3 days (`DELETE_MAIL_DAYS`, 0 = never) to
  the bin of its own Gmail account. Gmail deletes it for good 30 days later. Percy only does this with
  mail it has already handled. Other mail in the account and the user's own mailbox are not touched.
- Alerts and digests pass through Telegram, WhatsApp or Gmail, which are outside services.
- Mail text is treated as data in every prompt. A mail can at most cause a wrong label or, if the
  user allowed it, a calendar entry or a meeting poll.
- Settings and voting links are secret and personal. Whoever has the link can use it.
- `.env`, `google_key.json` and the database must never be committed.

## Known limits

- Percy reads the first 5 attachments of a mail and the first 2,000 characters of their text. In photos and scans,
  the text recognition makes mistakes, especially with German umlauts and handwriting. Old Word and Excel files (`.doc`,
  `.xls`), videos and zip files are not read, only their names.
- Users must sign up with exactly the address from which they forward.
- The small model makes mistakes, and it needs a few seconds up to half a minute per mail on
  our test laptop. Percy handles one mail after the other, so a large batch takes long.
- Gmail may put a mail into the spam folder. Percy only reads the inbox.
- If the date of an event is not clear, Percy adds nothing to the calendar. "Next Friday" always means the
  coming Friday.
- Meetings are 30 minutes long and offered from Monday to Friday, 9:00 to 17:00.
- While a meeting poll is open, other mails with the same subject do not start a second poll. After it is
  closed, a new mail does, but a reply ("Re: ...") does not.

## Moving to Outlook later

Only `mailbox.py` (read) and `mailer.py` (send) know about Gmail. To use Microsoft Graph, replace
the functions in these two files, and check in which header Outlook names the user who redirected
the mail (`_forwarded_by` in `mailbox.py`). The rest stays the same.
