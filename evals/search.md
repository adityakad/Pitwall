# Does the first search find the right rule?

Written by `make eval-search`. No model is asked anything here: this is the search alone.

| Questions in | First | In the first three | Among what the model reads |
|---|---|---|---|
| the rulebook's words | 77 / 85 (91%) | 83 / 85 (98%) | 85 / 85 (100%) |
| everyday words | 105 / 170 (62%) | 153 / 170 (90%) | 167 / 170 (98%) |
| everyday words, written for this | 26 / 59 (44%) | 42 / 59 (71%) | 55 / 59 (93%) |
| everyday words, held out | 25 / 59 (42%) | 42 / 59 (71%) | 45 / 59 (76%) |

## Not among what the model reads

- `e078` Are decisions against an engine maker over its cost cap made public? (E7.3.2: place 16)
- `e129` What if a team sends the FIA missing cost cap papers too late? (D8.6.3: place 19)
- `e133` What makes an engine maker's cost cap offence worse? (E8.5.2: not found)
- `q021` How do they tell one driver's tyres from another's? (B6.2.5: place 13)
- `q022` Can a car run softs at the front and hards at the back? (B6.3.3: place 41)
- `q023` Who can drive when new tyres are tested on a race weekend? (B6.6.4: place 34)
- `q058` Do the people changing the wheels need crash helmets? (B1.6.2: place 14)

Those of the group “everyday words, held out” are only counted, so that nobody fixes them
one by one and then believes the score.
