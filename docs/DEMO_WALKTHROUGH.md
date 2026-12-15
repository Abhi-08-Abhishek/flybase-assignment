# Video guide (about 7 minutes)

Use your own voice. Say what you really did. Open the live link, not your laptop version.

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | Opening screen | Who this is for, and the three things it does: log, alert, find. |
| 0:30 | Car park sample: summary, objects, event log, map | This is a real video. The clock, GPS and battery are simulated. |
| 1:30 | **Upload video**: a short clip (about 25 s) | Logs appear while it runs. Explain 6 frames per call and object memory. |
| 2:40 | **Simulate event**: Truck at garage, Fire at garage, Loitering | Fixed rules decide alerts. |
| 3:40 | Frame search: "show all truck events", then a From/To time | Every result is grounded in PostgreSQL (`GIN`) + Pinecone (`gemini-embedding-001`, 768-d) hybrid ranking. |
| 4:10 | Questions: "What objects were in the video?", then "And when did it leave?" | Grounded tool-calling Q&A searches Postgres + Pinecone, keeps conversation context, and scrubs unverified frame citations. |
| 4:50 | **Experiments** page | One frame per call counted a car twice. Bursts did not. Memory did not change the count on these clips. |
| 5:40 | Your editor and your real first prompt | How you used AI tools, and one mistake you caught. |
| 6:30 | Report | Limits, and what you would do next. |

## Before you record

- Open the live link in a private window. Check that the samples load.
- Have the short clip ready. Do not use private footage.
- Practise "Why bursts?", "Why rules for alerts?" and "What happens when the AI fails?"

## Before you submit

Open the app, report and video links in a private window. All three must work without your account.
