# Roadmap

Where PitWall goes after the first 13 milestones. It starts from an audit of the live app, the code and the eval results on 22 December 2026; each phase lists what the audit found, what to change, and how we'll know it's done. Phases are ordered by how much they help someone using the app, and each one ships on its own.

| Phase | What changes | Status |
|---|---|---|
| 1. The living rulebook | A new interface: the rules as a car you can explore, and as a map | Done |
| 2. Answers you can trust | No false "from 2027" claims, everyday words understood, tables read properly | Done |
| 3. Explore the rules | Compare years word by word, jump to any article, share an answer | Done |
| 4. Fast and always up | Instant example answers, no quota surprises, tracing ready | Done |
| 5. Show the work | Public eval results and a look inside each answer | Done |
| 6. Two seasons | The 2027 rulebooks beside the 2026 ones, and a check for new issues | Done |
| 7. Lights out | The last forty minutes before a race in 3D, then a start of your own | Done |
| 8. The whole rulebook | The financial, operational and general rules, for both seasons | Done |
| 9. PitWall in other hands | The rules inside other AI assistants, and feedback from visitors | Done |
| 10. The car in numbers | Sizes and masses drawn on the car, season against season | Done |
| 11. A new season | 2027 becomes the season PitWall assumes, and 2026 stays to look up | Done |

## Phase 1: the living rulebook

**Found:** the interface worked but looked like any other chat box. The most interesting part, how the search finds the right articles, was invisible. One article quoted four times filled four cards. Coming back from an article lost the conversation.

**Changed**

- Every line of the regulations is a point of light, 10,984 of them. Technical rules form a car, each on the part it governs; sporting rules form the grid under it, spaced as Art. B5.1.2 says.
- Pick a part to see how many rules it has, read them, or ask a question about it.
- Asking a question takes the car apart into a map of the rulebook, where articles about similar things sit together. What the search found lights up, then what the answer cites.
- Progress is a set of start lights. One card per article holds all its quotes, each marked as checked.
- The open conversation is in the URL, so Back and reload return to it.
- Works by keyboard, on phones, in light and dark, with reduced motion, and without WebGL.

## Phase 2: answers you can trust

**Found**

- **False changes.** Two of the approved future versions are word for word the current rule (B2.5.2 and B5.2.2 for 2028), and most others change one sentence of a long article, but the prompt always asks for a "From 2027…" sentence. The live app said overtaking under a red flag "changes to the exact same rule text", and "From 2027 this changes to …" for the sprint pit exit time. Three of the eval's faithfulness misses (s014, s034, s056) come from this.
- **Page furniture.** Ten chunks contain text from a page's header or footer ("Issue 09 … ©2026 Fédération…").
- **Everyday words miss.** "How much does the car weigh?" is refused, although Art. C4.1 sets the minimum mass. "How many engines can a driver use in a season?" is refused too: the article says "Championship".
- **Tables are flattened.** The tyre allocation reads "Hard Specification 2 2 2", so the model has to guess which column is which.

**Also found on the way**

- **Deleted rules were being quoted.** The FIA publishes with its edits showing, and text extraction ignored the line through a deleted rule. PitWall explained a "Rain Hazard" procedure that no longer exists.
- **Limits without their exceptions.** "How many pu's can a driver take in 2026?" gave the extra unit allowed this year but not the limits it adds to, and two rewordings were refused.

**Changed**

- Struck-through text, headers and footers are left out, read from how each page is drawn and tagged. Tests run on the real PDFs, in CI too.
- Each later version is compared with the current rule in code. The model gets the exact difference, "2027 only" changes are understood, and a claimed change that nothing cited backs is taken out of the answer. Article pages show the same differences.
- A glossary adds the rulebook's words to a question before searching. It beat an LLM rewrite of the question, at no cost.
- Each item of a list and each row of a table can be found on its own. Tables keep their row and column names, in answers and on article pages.
- Articles that add to a limit, or limit it further, are read together with it.
- 35 questions in everyday language, written before the fixes.

**Done when:** no answer claims a change that isn't there (0 of 134), hit@5 on the new questions is at least 90% (30 of 31), and the existing scores don't drop (hit@5 80 to 84 of 85, citation accuracy 92.9% to 96.5%).

## Phase 3: explore the rules

**Found:** the browser is a list of links. The 2027 and 2028 versions are separate pages with nothing to show what differs. There is no quick way to jump to an article, and an answer can't be shared.

**Changed**

- An article that changes has a tab for each season, with the words that are new and the words that go marked against the season before. [One page](https://pitwall-web-one.vercel.app/regulations/changes) lists every approved change (17 then, before the 2027 rulebooks).
- Ctrl or Cmd + K jumps to any article, chapter, definition or part of the car. It runs in the browser, so it works while the API is asleep.
- A link to an answer carries the answer, with a signature so that nobody can make one up. Its quotes are checked again when it is opened, and the page says so if the rules have changed since.
- Beside each article: its part of the car or its place on the map, and the five rules closest in meaning outside its own section.
- Defined terms are explained in place, by pointer, keyboard or finger. Article numbers in the text became links on the way.

**Done when:** you can go from "what changes in 2027?" to the exact words in two clicks. It takes one: "Changes" in the top bar.

## Phase 4: fast and always up

**Found**

- The example questions, the first thing most people click, call Gemini again after every restart. Answers took 1 to 16 seconds in local tests.
- The rate limiter keeps an entry for every address it sees: 50,000 made-up addresses stay in memory after the daily cap is reached.
- One failed Gemini call can fail the whole CI eval.
- Tracing is built but off on the live API, because its Langfuse keys aren't set.

**Changed**

- The 20 suggested questions are answered ahead of time by the same pipeline and shipped with the web app. They were meant to be built on each deploy; they are committed instead, so a deploy needs no key and uses no quota, and a test checks their quotes against the current PDFs.
- An answer that names none of the articles it cites now gets them added. The second model leaves them out sometimes; reading the prepared answers showed it.
- The limiter remembers only the requests it let through: 50,000 made-up addresses leave 300 entries.
- When Gemini is overloaded or out of reach, the CI eval asks again after one minute and after three. It no longer runs for code that can't change an answer.
- The answers fall back to a second free model when the first is busy, and name it. Done early, in phase 2.
- Tracing is ready: every trace says how it ended, so what PitWall couldn't answer can be listed, and the page tells visitors that questions are kept. It fits in the free plan's memory.

**Since then:**

- Both Langfuse keys are set on Render, and the live API reports that it records questions (23 December 2026). Next is reading them for gaps.
- The sleeping server wakes in 38 seconds instead of 61 (28 December 2026). Starting needed 5.5 seconds of processor time, and the host gives a tenth of a processor; [what was cut](../README.md#deploy) leaves every answer as it was. Any page wakes it now, not only the front page.

**Done when:** every suggested question answers in under a second, even when the server was asleep. In the browser tests, with an API that never replies, it takes about a tenth of a second.

## Phase 5: show the work

**Found**

- The evals are the strongest part of the project, and a visitor to the live app never saw them.
- An answer said which articles it read, but not how they were found. Places in each search were thrown away after merging, and the scores shown for articles added later were copies of another article's.
- A shared link had no picture. Its text came from the API, which can take most of a minute to wake, longer than a chat app waits for a preview.

**Changed**

- [An evals page](https://pitwall-web-one.vercel.app/evals): the score, a bar for each of the 135 questions, what PitWall said to each and why it was marked wrong, the runs so far, and what they decided: hybrid search, no reranker, a word list instead of another AI call, the quote check, later seasons compared by code. It also says what the numbers don't show.
- `make eval-publish` adds a finished run to the page. A test keeps the page, the history and the question set in step.
- "How this was answered" under each answer: each article's place in the search by words, the search by meaning and the merged list, which articles were added and why, the rulebook's words added to the question, then tokens, time, cost and the quote check. Prepared answers have it too; making them again for it took no Gemini calls.
- Each shared answer has its own preview image: the question, and the map of the rules with the cited articles lit up. When the API is asleep, a general one comes after four seconds.
- The README opens with a 15-second film, recorded by a script (`make web-demo`), and the code has a licence (MIT).

- **Deleted rules are named.** A person reviewed the 35 everyday questions and didn't accept "not covered" for "What is a Rain Hazard?": the rule is still in the PDF, crossed out. PitWall now says it was deleted and shows it with the line through it. Its text still never reaches the search or the model.

**Caught on the way:** the first version of the preview images sent any letter our fonts lack to an outside service, and failed without it. They now draw only what is in the repository.

**Done when:** someone can judge the engineering without opening the code.

## Phase 6: two seasons

**Found**

- The FIA published the 2027 Sporting and Technical Regulations on 10 December 2026. PitWall didn't have them and didn't notice: it still answered questions about 2027 from an appendix of the 2026 rules.
- The new files mark deleted text in their own way: the old and the new number are often one piece of text, "350 375 kW".
- The FIA uses article numbers again for other rules. Art. B8.2.7 is about replaced drivers in 2026 and about seals in 2027.

**Changed**

- Both seasons are read, and articles are matched by what they say. Of the 2027 rules, 159 are reworded, 29 new, 23 renumbered and 9 gone; the other 1,102 are the same word for word and stored once.
- A question is answered from the season it asks about. Searching both at once had made answers about 2026 worse.
- [The page of changes](https://pitwall-web-one.vercel.app/regulations/changes) shows them on the car, on a board of the numbers people know, and by chapter with the words around each edit. Every rulebook can be browsed for either season, and an article says what the next one does with it.
- 16 eval questions about 2027 and 2028, on rules of each kind. Citing the 2026 article that happens to have the number doesn't count.
- Once a week a workflow compares the FIA's list with the files PitWall uses, and opens an issue when there is something newer.

**Caught on the way**

- One article (C5.2.4) and part of a definition had been missing from the 2026 rules since the start. They stood out as "new in 2027".
- Texts announced for 2028 were filed under "Approved changes" instead of their chapter, so the search missed "How heavy must the power unit be in 2028?". A new eval question showed it.
- The full eval refused a right answer about the 2027 pit lane: "may be amended by the Race Director", the rule's own words, looked like an invented change. It also refused "this sentence is removed", because the model quoted the note about the change and not the rule.
- With a second season to read, the model often left out that every driver gets an extra set of power unit parts in 2026. Whether that condition is met is now worked out in code. After going live, the same gap showed for 2027 ("In the 2026, 2027 and 2028 Championship"), so it is worked out for the season asked about.

**Measured:** 146 of 151 questions right (before: 128 of 134), 13 of the 14 about 2027, and no invented change. An answer costs an estimated $1.72 per 1,000 instead of $1.32, because the model reads both seasons' text.

**Added after:** the eval now checks what an answer [leaves out](../README.md#what-an-answer-leaves-out). The incomplete 2027 answer above had cited the right article, so no score had shown it. Seven answers that counted as right turned out to miss an exception: 140 of 152 questions are right by the stricter count.

**Next:** get those exceptions into the answers. The prompt can ask for them, but that changes every answer, so it needs a full eval run before and after. And the 2026 season is over: see [phase 11](#phase-11-a-new-season).

**Done when:** the scores for 2026 questions hold, and questions about 2027 are answered from the 2027 rulebook.

## Phase 7: lights out

**Found:** the car on the front page is what people remember, and then the other pages are text. The Sporting Regulations hold a story that is timed almost to the second, and it was spread over ten articles.

**Changed**

- [A page you scroll](https://pitwall-web-one.vercel.app/start) runs the clock from forty minutes before the formation lap to the lights. The grid fills with 22 cars, guests leave at ten minutes, the tyre blankets go cold at five, the engines start at one. Each step quotes its article.
- Then the start is yours: five seconds of blue, five red lights one second apart, and a wait nobody knows. Moving after the third light is a false start, as Art. B5.11.1 has it. Otherwise you get your reaction time.
- It is drawn with the same hand-written WebGL as the car, without a library, and only while something moves. It works by keyboard, on phones, in light and dark, with reduced motion, and without WebGL.
- A test checks every quote on the page, and the numbers behind it, against the 2026 and the 2027 PDF.

**Done when:** every step on the page can be opened as an article, and the page asks nothing of the API or of Gemini.

## Phase 8: the whole rulebook

**Found:** PitWall reads two of the six sections. The FIA publishes the other four in the same format, for 2026 and 2027: general provisions (A), financial rules for teams (D) and for power unit manufacturers (E), and operational rules (F). "What is the cost cap?" is one of the first things people ask, and PitWall refuses it.

**Found out first**

- *Does it fit in 512 MB?* Not at first: 538 MB. The rules are now loaded once, and the vectors are read from a file in small batches. It peaks at 394 MB, less than with two sections.
- *Do questions about the car still find the technical rule?* Nearly always. On the 131 older questions the right article is among the first five for 96.9%, against 98.5% before: two lost their place to rules from the new sections.

**Changed**

- All six sections are read for both seasons, with the same matching of articles and the same page of changes: 409 rules change in 2027. The check for new issues covers them too.
- 28 eval questions on the new sections, committed before search was touched. The cost cap moved from "must refuse" to "must answer". The right article is among the first five for 96.7% of them, once the glossary knew that people say *budget cap*, *salaries* and *summer break*.
- The regulations have a front page that shows [the whole rulebook](https://pitwall-web-one.vercel.app/regulations): one block for each of 2,436 rules, coloured by what becomes of it in 2027.
- Before it answers, the model lists what limits, extends or lifts the rule, so that exceptions aren't left out.

**The first full eval wasn't good enough to go live** (24 December): 139 of the 152 older questions were right, against 140 before, and 21 of the 28 new ones. Reading every miss showed why, and led to these changes:

- *Exceptions had crowded out the rule.* Asked how a virtual safety car is announced, the answer left out the light panels. The instructions now want the direct answer first and the whole rule before its exceptions.
- *Terms were repeated instead of explained.* The accounts are due "by the Full Year Reporting Deadline", and that this is 31 March stands in an appendix the model never saw. A definition with a date, an amount or a percentage in it now comes with the rule that uses it.
- *Made-up names.* The model called a TTCS a "Timed Track Competition Session"; it is a Total Time Classified Session. Neither the quote check nor the judge noticed. The model now gets the rulebook's own names, and code corrects one that is spelled out wrongly.
- *The right rule wasn't there.* For three questions search never brought it to the model. Word search now knows the rulebook's abbreviations, an article found in several parts takes one place, and a rule that refers to the best result is read with it. The right rule now reaches the model for all 161 questions, and for 140 of 143 rewordings instead of 135.
- Answers became longer, so the web app shows the direct answer first and the other points under it, one a line.

**The second one was worse** (25 December): 134 of the 152 older questions and 23 of the 28 new ones. So it stayed off again. Asking for "the whole rule" had made answers longer, 76 words instead of 45, and less direct. What changed:

- *The model thinks before it answers.* It hardly did, because nobody had set it. This does more than any wording: with it, 23 of 30 hard questions were right instead of 15. An answer takes about four seconds instead of three.
- *The shortest answer comes first.* The model writes down "Yes", "No" or the amount before the full answer, which starts with it.
- *Article numbers are checked against the words.* Two answers quoted one article and named the one next to it. Code now puts that right.
- *A name spelled out inside a quote* ("Total Time Classified Session (TTCS)") made the quote fail its check. It is matched to the rule's own words again.
- *The judge sees what the answer was written with:* what abbreviations stand for, and what an article such as B8.2 is about. It had marked right answers down for things it couldn't know. This changes the measuring too, but not by much: of the 12 misses of the version that is live, the judge alone decided one.

**The third one held** (26 December): 140 of 152 and 25 of 28 in one pass, then 145 and 25 after five faults were fixed that the answers had shown. The worst of them: "3 engines and one more this season" was told as "4 engines".

**Done when:** the new questions reach the same scores as the old ones, and the old ones don't drop. The old ones rose from 140 to 145 of 152. The new ones are close, not equal: 25 of 28 (89%) against 95%. Two of the three misses are refusals with the right rule in front of the model.

## Phase 9: PitWall in other hands

**Built**

- An MCP server at `/mcp`: an AI assistant can search, read and compare the rules itself. It needs no model of its own, so it costs no quota. It is one new dependency, the official SDK, and 27 MB: 414 MB at peak of 512.
- A [page about it](https://pitwall-web-one.vercel.app/connect) that calls the four tools from the browser. The reply is drawn as a sound wave of its words, a bar for each: point along it and the text follows.
- "Was this right?" under each answer, kept with its trace in Langfuse. `make eval-ratings` turns the wrong ones into drafts of eval questions. Only answers PitWall gave can be rated, and who rated them isn't kept.
- Questions that mean the same get the same checked answer, without asking Gemini again. Comparing embeddings, the usual way, can't tell "opens" from "closes"; comparing words mixes up none of 618 lookalikes and recognises 83 of 148 rewordings. The evals page lets you look for a better line.

- The AI judge measured against mistakes planted on purpose, which code makes and which need no person: `make eval-judge` changes a number by one, turns a rule around, adds a claim, invents a change or takes a fact out, in answers that passed every check. The judge found 75 of 75.

**Left out**

- The same judge against a person's marks on real answers. So nobody knows how often the two agree, and the README and the evals page say so. It can still be done: `python -m pitwall.evals sample` picks the answers to mark, and `agreement` compares the marks with the judge's.

## Phase 10: the car in numbers

**Built**

- A page (`/car`) with lengths, widths, heights and masses drawn on the car, each with its article, and a switch that turns the 2026 car into the 2027 one.
- The boxes the car has to fit in. Appendix C2 describes 41 of them in words: draw this shape, pull it into a block, cut it with that plane. PitWall reads those steps and carries them out, for both seasons, and shows each box being built. A step it doesn't know is an error, not a guess. Comparing the finished solids gives what 2027 moves, such as a floor that starts 300 mm further back.
- The car of the front page is redrawn to fit those boxes, and a test holds it to them. It was up to 158 mm outside before, at the rear wing.
- A daily question (`/daily`) with three choices. The 25,528 lines of the rules stand as a question mark, pass the map of the rulebook, where the article that settles it lights up, and spell the answer. Sixty questions are ready, each with a quote that a test finds in the PDFs. The last seven days can be played, and a day can be sent to a friend without giving the answer away.
- One movement from page to page: the car, the map, the wall of rules, the question mark and the grid turn into each other instead of loading anew. Every line of the rules flies from its place in one picture to its place in the next, and on pages without a picture it waits in the wordmark.

## Site polish: found, and usable by everyone

**Built** (29 December)

- A sitemap of every page and a robots file. Each page names its own address, and each rule's page has a title that says which rulebook it is from.
- Everything the accessibility checker axe finds on 15 pages is fixed: buttons whose spoken name wasn't what they show, two texts too faint in dark colours, links too small for a finger, a list outside any landmark, a code box the keyboard couldn't scroll. New: a link that skips the menu, answers read out as they arrive, and room for the menu on the narrowest phones. The same check now runs in CI on every kind of page.
- The page of changes no longer waits for its 4,500 elements to show its top, and the footer doesn't jump while a page loads. On a slowed phone (1.6 Mbit/s, a processor four times slower) the live front page and the page of changes show their heading after 1.0 to 1.3 seconds, with the 3D picture on.

**Left alone**

- Lighthouse gives the front page about 80 of 100 for speed with the 3D picture and 95 without it, and the page of changes 70 and 90. The test machine draws the picture without a graphics chip, so a real phone should do better. That hasn't been measured.

## Was that legal?

**Built** (29 December)

- A page (`/was-that-legal`) where you describe what happened. A light panel beside the track shows the verdict with its flag. Below it are the rule that decides it, the penalty it names, each quoted word for word, and what would change the verdict if it had been told.
- The penalty is read from the rule's own words by code. When a rule names none, the page shows the list the stewards choose from, and says so.
- 123 test incidents, each with the right verdict. CI judges 20 of them when something changes that could change a verdict.

**Found on the way**

- Fixing what the test showed made it perfect on the test and no better on anything else: 24 of 30 unseen incidents were right at first, and 22 of the next 30 after the fixes. The rule itself wasn't found for one in four, because people don't talk like a rulebook. Now a small model says what a rule about it would be about, and that is searched for too. On 30 more unseen incidents 25 are fully right and 26 have the right outcome, which is better, though not by much more than chance. By the rules of 2027 it is 26 and 26.

**Left out**

- The International Sporting Code, which has the rules on racing each other and on behaviour. It isn't among PitWall's documents, so the page says that such a case is not in these rules.

## Phase 11: a new season

**Found:** PitWall assumed 2026 everywhere: in the ids of its data, the instructions for the model, the test questions, and the wording of every page. The plan had been to take the 2026 files out on 1 January 2027. But people go on asking about the season they watched, and saved links point to its rules.

**Built**

- One line in `data/sources.json` says which season is in force. What is "now", what is over and what is still to come follows from it, and the ids of the rules don't change, so old links open what they always did.
- 298 texts of 2026 stay, marked as over. They are searched when a question is about 2026, and never given as today's rule.
- "Is this new this year?" and "Did it get more expensive?" are answered by comparing both seasons in code. The first trial refused three questions of this kind although the rule was there to read: the model wasn't told that a rule had ended, or that one was new.
- What 29 test questions expect was brought up to date. Six new ones ask what a season brought and how a rule was before it.
- A price in the middle of a long appendix wasn't found any more, because the text before it had grown and pushed it to the end of a passage about something else. A new topic in a long text now starts a passage of its own.
- The judge marked right answers down: it read the two ways to get an extra engine as both needed, and didn't know what year it is. It is told both now. A changed judge marks every answer again, and is tested again with mistakes planted on purpose: it saw 74 of 75, and let a wrong number pass.
- It went live on 1 January 2027. The live test still named a rule by its 2026 number: the 1,000 V limit moved from C5.17.6 to C5.17.5. The site had it right.

## Automatic rule updates

**Built** (29 December)

- When the FIA publishes a newer issue, PitWall reads it within a day, prepares the whole update and opens a pull request. It says what changed, word by word, and what that touches: known numbers, prepared answers, test questions. Nothing goes live until a person merges it.
- A rehearsal goes through every step with the current issue, as if it had just come out, and has to end with exactly what is in the repository.
- The tests on what a page says run on the issues they were written with. What has to be true of any issue is tested on the current ones. So a new issue only fails a test when something needs a person.

**Found on the way**

- Some of the FIA's files draw "ff" as one shape and don't say what it stands for: four of the nine before today's, and one of today's twelve. "Effect" came out as "ebect". The file's other words now decide what a shape is. The site had one such word, "Coeaicient" in F4.10.1 for 2028. It also showed an empty box for a tick in Appendix C5 for 2027.
- Between Issue 08 and Issue 09 of the 2026 Sporting Regulations 64 rules differ. 13 of the 20 example answers would stay as they are, the rest would be asked again.

**Left out**

- A new season's rulebooks are reported but not added. How two seasons fit together was decided by hand for 2027.

## Wrong answers

**Built** (1 January 2027)

- PitWall looks again before it refuses: a small model says what a rule about the question would be about, PitWall searches for that, and reads the rules next to what it finds. Only the questions it would otherwise refuse take longer.
- Long rules are no longer cut in the middle. An article of up to five parts is read whole. Longer ones come with what the list is about, whole sentences at both ends, and a note that there is more.
- What the model keeps forgetting is added by code: that an extra engine is "for every driver" this season, and a short list that an answer announces and leaves out.
- 104 new test questions, all worded the way people ask, which makes 294. On the 48 that were kept aside it went from 35 right to 43. On the 190 older ones from 179 to 186, but those were in view.

**Found on the way**

- Most mistakes on new questions were refusals, and in all of them the first search had missed the rule. It was often next door: the search found D8.10.1 and D8.10.3, and the answer was in D8.10.5.
- A better instruction didn't help where the model forgot something. Another wording for the extra engine made a different question worse, so it went back to what it was, and code does it.
- Half a fix can be worse than none. Once part five of the excluded costs came with its heading, "must be excluded", PitWall took it for the whole list, and said that advertising counts towards the cost cap. It doesn't: it is item a. A note that there are other items wasn't enough; reading the whole list was.
- The first look at the live site found one the 294 questions don't ask: "Does the money a team spends on advertising count towards the cost cap?" was refused, with the list of excluded costs at place 44 of the search. Two lines in the glossary put it first, for travel costs and salaries too.

**Left out**

- The five of the 48 that are still wrong. Fixing them would only show that these five are fixed. They are part of the test now, and the next new questions will tell.

## The rulebook log

**Built** (1 January 2027)

- [A public log](https://pitwall-web-one.vercel.app/regulations/log) of all 62 issues the FIA has put out since October 2024, each compared word by word with the one before. That gives 3,162 changes to rules, with a page for each issue.
- A picture of today's rulebook plays through those days: each rule is a block that lights up when its words change.
- Every rule's own page lists the issues that changed it. Articles got another number 806 times on the way, and the history follows them.
- The daily check adds a new issue in the same pull request that puts it in use. The page says when PitWall last looked.

**Found on the way**

- 15 of the older files were refused or read wrongly: their covers have no title, and their headings a space before the colon. The first Sporting issue came out as 111 passages, and is 363.
- The FIA's pink text, which marks its changes, is a good test. All 634 rules with a longer pink passage are accounted for: 591 are in the log, and in 43 the words had not changed, so the pink was an older one.
- A rule announced for 2027 in June 2026 had the same address as the rule itself half a year later, so its history began with the announcement. The two are kept apart now.

**Left out**

- Three issues have no comparison: the first rulebooks about money number their articles in another way. The log says which.

## Better search

**Built** (2 January 2027)

- Every rule now comes with the questions that fans would type to find it: 8,600 for 2,318 rules, written ahead of time by a free model and searched together with the rules. Nobody sees them, and answers still come from the rule itself.
- Twelve more everyday words that stand for a word of the rulebook, such as "throttle", "spec parts" and "warm-up lap".
- 118 new test questions for the search alone. Half were locked away while the work went on. On those the right rule reaches the model for 45 of 59, where it was 39. On the other half, in view all the time, it went from 44 to 55.
- One command measures the search without asking any model, and CI runs it before every eval.
- A new issue of a rulebook gets its questions in the same daily update.

**Found on the way**

- A question written for a definition does harm. "What is the budget cap?" found the meaning of the term first, and the article with the amount fell out of what the model reads. Definitions get none.
- The most careful version isn't the best. One vector for each written question found no more than one for all of a rule's, and needs three times the memory.
- Free models talk to themselves now and then: "// This is a comment. I will remove it." stood among the questions, and one endless word. A check keeps such lines out.
- The app's peak memory varied between 410 and 470 MB from one start to the next, of the 512 there are. The C library keeps large blocks for later once it has freed one. A single setting stopped that, and it is now about 410 every time.

**Left out**

- The 14 of the 59 locked questions that are still missed. They are counted but not listed, so that nobody fixes them one by one.
- Reading eight passages instead of six. It would have found a few more, with a quarter more text for every answer.

## Rules for every phase

Free tiers only, no new paid service without asking. No secrets in the repository. Few dependencies. Tests are written with the code. Each phase ends with the evals run and the live app checked.
