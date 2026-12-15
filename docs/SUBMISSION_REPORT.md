# Drone Security Analyst: report

> Draft. Replace every **[Your words]** part, then remove this line.

Live app: https://drone-security-analyst-9pvp.onrender.com · Video: **[link]** · Code: https://github.com/Abhi-08-Abhishek/flybase-assignment

## 1. What it does for a property owner

A guard cannot watch hours of patrol video. This agent watches it, writes down what it sees, raises alerts with a suggested action, and answers questions. Every answer links to the video frame that proves it.

| Need | Example from the app |
| --- | --- |
| Log what happens | `Blue Ford F150 spotted at garage, 12:00.` |
| Warn about danger | `Person loitering at main gate, 00:01.` |
| Find evidence later | Search "show all truck events", filter by zone or time, or ask a question |

## 2. How it works

![Architecture](diagrams/architecture.svg)

1. **Frame selection.** OpenCV reads one frame a second. A frame goes to the AI when something moves (at most every 2 seconds), when the drone enters a new zone, or after 8 quiet seconds.
2. **Burst analysis.** Gemini gets 6 frames in one call, with a list of objects already seen. It can then say "this is still vehicle V1" instead of inventing a new car.
3. **Object memory.** Plain code checks the AI's claim. If the AI says a blue car is the known white car, the code rejects it. Memory counts visits, people at once, and how long a person stays.
4. **Alert rules.** The AI reports what it sees, such as a fire or a person. Fixed rules then decide the alert. For loitering, the AI's word is not enough: the person must really stay 30 seconds. The AI can also reword the suggested action.
5. **Evidence store.** SQLite saves results after each burst, so logs and alerts appear while the video is still being processed.
6. **Questions.** Gemini picks read-only lookups and answers with frame links. Links that the lookups did not return are removed.

If the AI fails, a frame is marked "unavailable". It is never marked "clear". Typed text that the app does not understand is logged as "Unrecognised observation". Without an AI key, the typed-event simulator, search and basic questions still work.

### Alerts

| Level | Alerts |
| --- | --- |
| Critical | Fire or smoke, explosion, gas leak, weapon, intruder or break-in, person down, loitering (someone stays 30 s, or an operator types it), person at the perimeter between 22:00 and 05:00 |
| Warning | Same vehicle comes back (30 s out of view, or typed as entering again), battery at 20% or less, unsafe altitude |

### Why these choices

| Choice | Reason | What I gave up |
| --- | --- | --- |
| Gemini Flash-Lite, not CLIP or BLIP | It reads several images in order, returns structured data and also answers questions. CLIP only scores text against an image, and BLIP describes one image at a time. | Needs internet and has a cost. I did not test CLIP or BLIP. |
| Six frames per call | Fewer calls, and the model sees movement | One failed call affects 6 frames |
| Rules for alerts | Same input, same alert. Easy to test and explain | New alert types need code |
| SQLite | One file, with full-text search included | One server only |

## 3. What I tested

### Three ways to show a video to the AI

Two real clips, same frames, same model (`gemini-3.5-flash-lite`). Cost is measured tokens times a list price of $0.30 (input) and $2.50 (output) per million tokens.

| Clip | Method | AI calls | Cost | Vehicles counted |
| --- | --- | ---: | ---: | --- |
| Car park, 54 s | One frame per call | 22 | $0.0178 | 4 (one white car counted twice) |
| | 6 frames per call | 4 | $0.0148 | 3 |
| | 6 frames + memory (used) | 4 | $0.0154 | 3 |
| Street, 24 s | One frame per call | 12 | $0.0194 | 3 |
| | 6 frames per call | 2 | $0.0117 | 2 |
| | 6 frames + memory (used) | 2 | $0.0119 | 2 |

**Result:** bursts need over 80% fewer calls and split vehicles less often. Memory cost slightly more and did **not** change the count on these short clips. I kept it because it is designed for a vehicle that returns in a later burst, but these clips do not prove that it helps.

**Not measured:** precision and recall against human labels. **[Add the scores here after labelling, or keep this sentence.]**

### Which frames to send

| Policy, car park clip | Frames analysed | AI calls | Cost per drone-hour |
| --- | ---: | ---: | ---: |
| Every second, one per call | 54 | 54 | $2.91 |
| Every second, six per call | 54 | 9 | $2.51 |
| Movement, 1 s gap | 32 | 6 | $1.49 |
| **Movement, 2 s gap (used)** | **22** | **4** | **$1.02** |
| Movement, 4 s gap | 13 | 3 | $0.60 |

A 4-second gap is cheaper, but it can miss a person who is visible for a moment.

### Alert rules

On 19 written scenarios, the rules gave 0 false alerts and 0 missed alerts. A simple "alert on any object" baseline gave 6 false and 3 missed. These scenarios were written together with the rules, so this shows that the rules work as designed. It does not show that the AI sees everything.

## 4. What went wrong, and what changed

The first version passed its 31 tests but failed on a real clip:

| Problem | Cause | Fix |
| --- | --- | --- |
| People walking past were "loitering" after 2 seconds | It counted frames, not time | Measure how long a person stays |
| One van and one car became 5 vehicles | The AI used a new name each time | Bursts, object memory, stable names |
| 7 of 24 frames were lost | 15 calls a minute limit | Bursts, a rate limiter and retries |
| A fire was logged as "Perimeter clear" | No emergency rules | Fire, weapon, break-in and person-down alerts |
| A light blue car was merged into a white one | The AI reused a known reference | Reject a match when colours disagree |
| "No person visible, fire at garage" was logged as clear | The word "No" removed the whole sentence | Remove only the part that is absent |
| A truck typed as entering at 08:00 and 17:00 was one visit | Only an empty frame in between counted as leaving | Entering again much later is a new visit |
| The AI called a group "loitering" after 8 seconds | A rule trusted the AI's word | The person must stay 30 seconds |
| An answer linked to a frame that does not exist | The AI invented it | Remove links the lookups did not return |

After the changes, the same street clip gave one van, one car and no lost frames. Each fix has an automated test.

## 5. Scaling from 1 to 100 drones

These are calculations from the car park clip, not a load test. Each drone flies 8 hours a day.

| Drones | AI calls per minute | AI cost per day |
| ---: | ---: | ---: |
| 1 | about 4 | about $8 |
| 25 | about 111 | about $204 |
| 100 | about 444 | about $816 |

The free limit of 15 calls a minute covers about 3 such drones at most. A daily limit can be lower: one drone needs about 2,100 calls in 8 hours. For more:

- **Processing:** replace the two in-process workers with a queue and separate workers.
- **Storage:** move from SQLite and local files to Postgres and object storage.
- **Cost:** run a small detector on the drone or dock, and send only interesting bursts to the AI.
- **Access:** add login and separate customers. The demo has neither.

## 6. Limits

- The two clips are fixed cameras, not drone footage. Moving-camera video is not tested.
- Clock, GPS and battery are simulated. The app is not connected to a drone.
- Typed events use a fixed word list. Unknown words are shown as "Unrecognised", without an alert.
- People are counted, not identified. Two people who swap places look the same.
- Two similar cars that appear within 30 seconds can be counted as one. This happened with two white cars in a test upload.
- A short event between two selected frames can be missed.
- Two short clips cannot prove accuracy at night, in rain or at another site.

## 7. How I used AI tools

AI coding tools (Codex and Claude Code) wrote much of the code, tests and the first draft of this report.

**[Your words: the first prompt you gave, one decision you made yourself, and one AI mistake you found.]**

## 8. What I learned and what comes next

**[Your words: what was new to you.]**

Next I would label real drone footage, measure precision and recall, and test a small on-board detector in front of the AI.
