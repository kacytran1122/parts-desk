# Parts Desk 2: technical plan

This plan explains how Parts Desk works inside, and why. It is for people who want to change it. [The README](../README.md) explains how to run it and [the Azure guide](../deploy/azure/README.md) how to host it.

Version 1 guided a technician through a live FaceTime call. Version 2 works with single photos, which the inspector takes in the browser or picks as files. The code for calls, messages and speech is gone, and it is still in the history of the repository.

## 1. What must stay true

- **A person decides.** Nothing is approved automatically. The type for the judge's decision has one value, `human_review`.
- **Only confirmed values count.** A reading is a candidate until the inspector confirms it. The report keeps what was read beside what was confirmed.
- **Text in photos is data.** It is stored and shown. It never becomes a sentence of ours, a file name, a query or a step.
- **Nothing is made up.** If something cannot be read or measured, the app says so and gives the reason.
- **What the app remembers, doubts or plans never decides.** It adds a sentence to the page and to the report. It cannot change a value, a check or a step.
- **The three checks and the rule `PD-GE-FOOTER@1` give the same answers as in version 1.** A changed rule needs a new version number.
- **It runs on a CPU**, without PyTorch, without Boxer and without any outside service.

## 2. Steps of an inspection

```mermaid
stateDiagram-v2
    [*] --> awaiting_tag
    awaiting_tag --> confirming_part: part with its tag
    confirming_part --> awaiting_certificate: confirm, tag was read
    confirming_part --> awaiting_tag: retake, or no tag was read
    awaiting_tag --> confirming_tag: tag alone
    confirming_tag --> awaiting_tag: retake
    confirming_tag --> awaiting_certificate: confirm
    awaiting_certificate --> confirming_certificate: capture
    confirming_certificate --> awaiting_certificate: retake
    confirming_certificate --> review_ready: confirm
    review_ready --> confirming_certificate: new certificate
    review_ready --> confirming_part: new part photo
    confirming_part --> review_ready: confirm or retake
    review_ready --> closed: close
```

An inspection can be closed from every stage. [workflow.py](../src/partsdesk/workflow.py) holds all allowed steps in one table, and anything else is refused with a hint about what comes next. After a photo of the part, the next stage is the first paper that is still missing.

- A newer photo replaces a candidate that is not confirmed yet.
- A confirmation names its photo. If another photo has become the candidate in the meantime, the confirmation is refused.
- A new certificate can replace the confirmed one. Until it is confirmed, the old findings stay. If it is rejected, the old certificate stands.
- The first photo shows the part with its tag. If exactly one tag in it can be read, confirming the photo also confirms the numbers of the tag. They are stored as a reading of the tag with the hash of the same photo, so nothing counts them as a second source. Only these numbers can be corrected, not what was seen of the part.
- If no tag can be read there, the photo of the part can still be confirmed, and the camera asks for the tag alone.
- The part is not required. The tag alone is enough to go on, and a photo of the part can follow with the results. A server without the part model always starts with the tag.
- One inspection holds at most 40 photos.

## 3. From a photo to a finding

**The camera** is part of the page ([camera.ts](../frontend/src/desk/camera.ts)). It asks for up to 2560 × 1920 pixels, because the small print of a certificate reads reliably from about 1,250 pixels across the paper. The frame on the picture has the shape of the printed paper ([scenes.ts](../frontend/src/desk/scenes.ts), compared with the Python template by a test). One press makes one JPEG of exactly what the inspector sees. From there on it is a photo like every other: the server does not know whether it came from the camera or from a file.

| Folder | What happens there |
|---|---|
| [inputs/](../src/partsdesk/inputs/) | Reads the upload and its optional camera data. Both are untrusted. An error message never repeats what was sent. |
| [vision/](../src/partsdesk/vision/) | Decodes the photo and reads it: QR codes with OpenCV, text with RapidOCR, objects with YOLOE-26 through ONNX Runtime. |
| [geometry/](../src/partsdesk/geometry/) | Works out a rough size. |
| [agents/](../src/partsdesk/agents/) | Turns readings into findings, compares them, and plans the next step. |
| [memory/](../src/partsdesk/memory/) | Finds earlier inspections, learns from corrections, and holds the library of official texts. |
| [storage/](../src/partsdesk/storage/) | Keeps records and photos. |
| [api/](../src/partsdesk/api/) | Signs the inspector in and turns requests into commands. Also holds the public demo. |

[examiner.py](../src/partsdesk/agents/examiner.py) hands each photo to the agents that can read it:

| Photo | Agent | Findings |
|---|---|---|
| Tag | none, only the QR reader | Part number and serial number |
| Certificate | `paper_agent` | Blocks 7 (description), 8 (part number) and 10 (serial number), and a second reading of the two numbers |
| Certificate | `issuer_agent` | Whether the issuer's section in the footer is present, missing or cannot be judged |
| Part | `part_agent` | The part, how many other parts there are, the tag beside it, codes that could not be read, a rough size, the data plate |

Every finding is an [AgentFinding](../src/partsdesk/agents/finding.py). Its `claim` is always a sentence that we wrote. What the photo says goes into `value` and `text`. `confidence` is the method's own score, or empty when the method gives none. The crop is stored as a private file with its SHA-256 hash.

**The certificate** is straightened by its four corner marks first. A footer counts as missing only when its area is really in the photo. If it is cut off, the photo cannot be used, and the inspector is asked for another one.

**The second reading** takes the same pixels of blocks 8 and 10, raises the contrast, and reads them once more. It never replaces the first reading. It only shows where to look:

| Tried on | Numbers read | What the second reading did |
|---|---|---|
| 39 simulated phone photos, of which 19 were refused as too blurred | 40, all right | Agreed every time |
| Strips that were damaged badly on purpose | 87 right, 13 wrong | Gave no or another number for 9 of the right ones and 8 of the wrong ones |

So it catches many mistakes, but not all of them, and a doubt does not mean that the number is wrong. It makes the reading of a certificate about a third longer. Reading both strips in one picture was not faster, and it lost more of the right numbers.

**The part model** is one ONNX file. [export_part_model.py](../scripts/export_part_model.py) builds it from the original weights and from our search words, which were turned into numbers once ([prompts.py](../src/partsdesk/vision/prompts.py)). The app needs neither PyTorch nor Ultralytics. The model finds shapes well and names them badly, so its name for a part is only a hint, and no check uses it.

- **The words.** The model goes by looks. The first seven words for parts were all about round metal things, and the model missed angular and thin ones. We tried 116 words on the test pictures and kept the few that found something new: it finds thin sleeves as a "cup" and angular parts as a "gray block". The inspector reads a plain name instead, such as "cup or sleeve".
- **The limit** is low, a score of 0.15, because a missed part is worse than a wrong one. The inspector sees the outline and can take another photo. A data plate needs 0.25, and it has to be 0.1 stronger than a part on the same spot.
- **Which object is the part?** The one nearest to a tag that can be read, or else the largest one. We added one to three real objects to pictures of a part. The clearest object was the part in 54 of 207, the one nearest to the tag in 132 of 205. It was right in all 111 pictures where the part really was nearest to its tag and the tag could be read.

| Tried on | With the first words | Now |
|---|---|---|
| 301 pictures with one part | 218 right | 301 right |
| 44 objects in 6 real photos, outlined by hand | 14 found | 35 found |

## 4. Checks and judge

[rules.py](../src/partsdesk/rules.py) makes three independent findings from the confirmed values:

| Check | Possible results |
|---|---|
| Identifiers | Match, different values, or insufficient evidence |
| Issuer template | Section present, issuer verification needed, human review, or retake |
| FAA notice | Part named in the notice, or not. The supplier and the buyer always count as not verified |

[judge.py](../src/partsdesk/agents/judge.py) looks at the same confirmed evidence from another side. It lists what disagrees (different numbers, a correction by the inspector, a missing section, tags for different parts) and what stays open (values that could not be read, a second reading that gave another number, a block 7 that does not read as the FAA notice says, a part that was here before, no part photo, a data plate that nobody has read, whether the part is what the certificate describes). A value that the inspector typed is not treated as a second source. If block 7 is almost right, the question says that it may be a misreading, and the plan asks for another photo before it sends anybody to the issuer. In a try with simulated phone photos, the reader saw one letter too many in 2 of 50.

The judge does not change the three checks, and the checks do not know the judge.

## 5. Memory, doubts and plan

The server works these out anew for every answer, from what is stored anyway. Nothing about them is saved, so nothing can become out of date.

**Earlier inspections** ([recall.py](../src/partsdesk/memory/recall.py)). Was the same part number and serial number confirmed on a paper in an earlier inspection? The judge then says so, and the page lists the newest three, each with a button that opens it. A critical part has a serial number of its own, so either the part came back, or the number was used twice. An inspection that stopped before its certificate was confirmed is left out, because it has nothing to compare.

**The library** ([library.py](../src/partsdesk/memory/library.py)) holds seven short passages in our own words, each with a link to its official source. A small search compares the words of one sentence, and pairs of neighbouring words, with every passage (TF-IDF and cosine similarity). A sentence that a passage is about reaches 0.16 or more and any other 0.09 or less, so nothing below 0.14 is shown. A test holds every sentence that the judge can say against its source. Only our own sentences search. Text from a photo never does.

The passages were checked on 24 December 2026:

| Source | How |
|---|---|
| 14 CFR 45.15, 3.401 and 3.403 | Read in the copy of the Legal Information Institute at Cornell |
| EASA, parts distributed by AOG Technics | Read on the page of EASA |
| FAA notice and FAA Form 8130-3 | Only compared with quotes in web searches, because faa.gov refuses automated reading |

**Lessons** ([lessons.py](../src/partsdesk/memory/lessons.py)). What was read is compared with what the inspector confirmed, character by character, for the last 200 confirmed certificates. If a character was corrected at least once in twenty times that it was read, the next number with that character gets a hint. The hint disappears by itself when the reader gets that character right often enough.

**Doubts** ([reflection.py](../src/partsdesk/agents/reflection.py)). While a certificate waits for the inspector, each number can carry hints: the second reading gave another number, or none, or the only one, and which of its characters were corrected before.

**The plan** ([planner.py](../src/partsdesk/agents/planner.py)) has a goal and a list of tasks. Each task says why it is there and who does it, and one of them is next. A reading that waits for the inspector always comes first. Otherwise the order is:

1. Photograph the part with its tag, then the certificate, and compare them. The tag alone comes next when it could not be read beside the part, or after three photos of the part that led to nothing.
2. What another photo can settle: the certificate again, the part, the part again. The plan stops asking after three photos of the same thing that could be read, or three in a row that led to nothing.
3. What only a person can do: ask the issuer, look at the earlier inspection.
4. The last task is always the decision of an inspector.

After two photos of the same thing in a row that led to nothing, the reason of the next task says how to take a better one. The plan is only advice. The planner cannot reach the storage, and [workflow.py](../src/partsdesk/workflow.py) alone knows which steps are allowed.

## 6. Rough size

[base.py](../src/partsdesk/geometry/base.py) defines `SizeEstimator`: it gets a photo, the outline of a part, a tag and what is known about the camera, and it returns millimetres with a drawing, or the reason why there is no size. [factory.py](../src/partsdesk/geometry/factory.py) chooses by `PARTS_DESK_SIZE_METHOD`. An error in an estimator costs the size, never the photo.

**The QR code as a ruler** ([ruler.py](../src/partsdesk/geometry/ruler.py), [qr_scale_estimator.py](../src/partsdesk/geometry/qr_scale_estimator.py)):

1. Find the corners of the code to a fraction of a pixel, by laying our own drawing of the same code over the photo.
2. Get the focal length from the camera data, or from the way the square code is distorted.
3. Work out where the camera was. The printed width gives the scale, and the tag is assumed to lie flat on the table.
4. Look for the upright round part that hides exactly the outline that the detector found.

If that round part and the outline overlap by less than 90%, the part is not round or does not stand upright. Then only the area that it covers on the table is reported. The same happens when the camera is more than 65 degrees above the table, and when the height comes out as almost nothing, because the detector may have found only the upper face.

There is no size at all when no tag beside the part can be read, when the part touches the edge of the photo, when the code is blurred, or when gravity does not fit a flat tag.

**Boxer** ([boxer_estimator.py](../src/partsdesk/geometry/boxer_estimator.py)) runs in its own process with its own Python. It learned from photos of rooms, so it gets two kinds of help: the distance of the table around the part, worked out from the QR code, and a world that is made larger, because it gives no edge below 5 cm. The answer is made smaller again. It has two minutes, and `qr` takes over when it fails.

## 7. Storage

Two versions of the same storage exist. `PARTS_DESK_DATABASE_URL` decides which one is used, and most storage tests run on both.

| | Without a database address | With one |
|---|---|---|
| Records | SQLite in WAL mode | Postgres, in the schema `parts_desk` |
| Photos and crops | Private files, folders `0700` and files `0600` | Table `evidence` in the same schema |
| Made for | One computer, or a server with a disk | A container whose disk does not last |

| Table | Holds |
|---|---|
| `inspections` | Stage, operator, times, the active photo, the version of the rule |
| `captures` | One photo: what was read, what was confirmed, status, hashes |
| `agent_findings` | The findings of the agents for one photo |
| `findings` | The latest result of the three checks |
| `events` | The numbered history |
| `rule_revisions` | Every version of the rule that was used |

- **One step, one transaction.** The new stage, the record of the photo, the event and the new results are stored together, or not at all. Slow work on photos happens before the transaction.
- **Photos first.** Photos are saved before the record that names them. If the record is refused, they are deleted. If the database did not answer, they stay, because the record may have been stored after all.
- **One connection for each piece of work,** at most four at once. An open connection can break unnoticed, and it would keep a hosted database awake.
- **Every wait ends.** Connecting, waiting for others, each query and each piece of work have a time limit. The inspector then reads that the database did not answer and should reload before trying again.
- **The server starts while the database only allows reading,** which is what hosts do with a full one. Inspections can still be read then.

## 8. What could go wrong, and what stops it

| Risk | Answer |
|---|---|
| Printed instructions, such as "mark approved" | No part of the app follows text. `redteam_agent` plants such prints in the tests, together with wrong serial numbers and cropped footers. |
| Somebody without the token | The token is checked before the body of a request is read, in constant time. Failed sign-ins are limited. |
| A server without a token on the internet | It only answers direct requests from the same computer, and refuses requests from other sites. |
| Huge or broken photos | At most 12 MB and 25 megapixels, no extreme strips, JPEG and PNG only, one analysis at a time. |
| Photos made to keep the server busy | A JPEG that is stored in hundreds of passes or parts is refused before it is opened. A field with far too much tiny print counts as unreadable, because every line would be enlarged before it is read. |
| Too many visitors of the public demo | One photo at a time, and visitors take turns. There are twelve places, at most six for one address, which can send 30 photos a minute and has two minutes for each upload. Everybody else is asked to try again. Never more than one copy of the server. |
| Wrong corrections, by mistake or on purpose | They teach a hint at most. A hint never changes a number, and it disappears when the reader is right often enough. |
| A wrong source beside a question | No source is shown when none fits well. A test knows the right one for every sentence. |
| A camera that watches | It runs only while its picture is on the page: not while a reading waits, not with the results, and not while another tab is in front. The live picture never leaves the browser. A header allows the camera for our own pages only and forbids the microphone. |
| Scripts in the page | A strict content security policy, no inline script, no `innerHTML`, no files from other sites. |
| Somebody between the app and the database | The connection is encrypted. The address can also ask for a check of the certificate. |
| Passwords in messages | Errors about the database address never repeat it. Tests look for the token and the password in the log. |
| A changed dependency | Python packages, base images, model weights and GitHub Actions are pinned by version, commit or hash. The three Debian packages in the image are not. |

There is one operator token and no accounts for single inspectors. Limits are kept in the memory of the server, so there may be only one copy of it.

## 9. Container and hosting

The [Dockerfile](../Dockerfile) exports the part model in a stage of its own and builds the pages in another, so neither PyTorch nor Node.js ends up in the image. [start.sh](../deploy/start.sh) prepares the data folder as root and then starts the server as a normal user, who cannot get root rights back. When the container is told to stop, the server gives the photo that it is reading 25 more seconds, because Azure ends it after 30.

[main.bicep](../deploy/azure/main.bicep) describes the server on Azure: no copy while nobody uses it, one copy otherwise, `/healthz` for the start and for later, both secrets stored as secrets. Azure asks every second whether the server is ready, because the first visitor after a pause is waiting for that. It names the image by its digest, so exactly the tested image runs.

[demo.bicep](../deploy/azure/demo.bicep) starts the same image as a public demo, with `PARTS_DESK_PUBLIC_DEMO=1`. [demo.py](../src/partsdesk/api/demo.py) then builds a server that only has the public pages and one route for photos, which reads a part, a tag or a certificate. It opens no storage. The pictures of the evidence travel in the answer, as smaller JPEGs. The inspection itself runs in the browser, with the same rules in TypeScript. Azure puts the visitor's address at the end of `X-Forwarded-For`, and the limit for each visitor counts by that one.

[ci.yml](../.github/workflows/ci.yml) runs on every push to `main` and on pull requests:

1. The linters, the Bicep compiler and all tests, also against a real Postgres.
2. Build the image, and check that it refuses to start without a token, unless it is the public demo.
3. Walk an inspection through it with 1 CPU and 2 GB of memory, while a second inspector does the same, and measure how fast the health check answers.
4. Do it again with Postgres over an encrypted connection, throw the container away, and look for the same inspection with a new one.
5. Stop a container while it reads a photo, and wait for the answer.
6. Start the image as the public demo, visit it without signing in, and then take all of its places at once with the most expensive photos ([crowd_demo.py](../scripts/crowd_demo.py)).
7. Only on `main`: publish the image.

## 10. Decisions

| Decision | Reason |
|---|---|
| Agents are plain code with small vision models, not language models | Their results can be repeated and tested, they need no key, and a printed instruction has no effect. This goes for the plan and the doubts too. |
| A word search instead of a vector database | Seven passages need no more. It runs inside the server, and a test can check every sentence. |
| The app learns by counting, and only gives hints | A few corrections are too few to train a model. A count can be explained, and a wrong one does no harm. |
| YOLOE-26 instead of a detector of our own | It finds objects by words, so no training photos were needed. YOLO26 without words does not know parts or data plates. |
| The part comes first, and its tag lies beside it | The inspector has the part in the hand, and it is what the inspection is about. One photo then gives the part, its numbers and the scale for its size. |
| The camera comes first, and one press takes one photo | An inspector has papers in the hand, not files. Reading a live video would keep the small server busy, and nobody could say later which picture was read. |
| The size is shown but never checked | It is too rough, and the certificate does not state a size to compare it with. |
| Boxer is optional and separate | It was less exact for small parts, needs more memory than the free server has, and has a license of its own. |
| The public demo is a server of its own, not a part of the full app | It has no sign-in. What is not there cannot be reached by mistake. |
| The pages are written in React alone, without HTML files, and are built together with the container | Each page has one source, and nothing that a program wrote has to be stored and compared. |
| Photos in Postgres instead of a separate file store | One place to set up and to back up. It is enough for a training tool with a few hundred photos. |

## 11. Open points

- The live camera was tried in Chromium, Firefox and WebKit with films and drawings of the part and the papers, but not with a real phone, a real part and printed paper.
- The detector was tried on few photos of real parts, and its words were chosen on the same ones. It also outlines things that are no parts.
- The size was only measured on drawings, never on real photos of parts with a known size. The same goes for the second reading.
- The rule `PD-GE-FOOTER@1` says that the falsified certificates lacked the User/Installer Responsibilities. Web searches that quote the FAA notice confirmed the short block 7, but not the missing section. A person should open the notice and compare.
- The app learns from everybody who has the token, and it does not know who was right.
- Only the public demo has been tried on Azure itself, not the full app. The database has only been tried with Postgres 17, not at a host such as Neon.
- Data plates are found but not read. Names of parts are not reliable.
- There is no limit for all photos together, so a database can fill up. [The guide](../deploy/azure/README.md#when-the-database-is-full) says how to make room.
- The supplier and the buyer in the FAA notice are not compared with anything. That would need a purchase order.
