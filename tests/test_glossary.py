import re

import pytest

from pitwall.retrieval.glossary import GlossaryRetriever, expand, official_terms


@pytest.mark.parametrize(
    ("question", "term"),
    [
        ("how much does the car weigh", "mass"),
        ("how many pu's can a driver take in 2026", "Power Unit"),
        ("how many engines per season", "Championship"),
        ("tyres on a sprint weekend", "Alternative Format Competition"),
        ("how many staff can a team bring", "Operational Personnel"),
        ("is there a curfew?", "Restricted Period"),
        ("how much space is there between cars", "separated by metres"),
        ("how much battery energy can be recovered per lap", "Recharge"),
        ("how many miles is an f1 race", "Race distance"),
        ("what is the distance between two cars on the grid", "separated by metres"),
        ("can you appeal a grid drop", "drop of grid positions"),
        ("what's the engine's displacement", "cubic capacity"),
        ("how much money can a team spend", "Cost Cap"),
        ("can the f1 staff share a building with the road car company", "segregation"),
        ("what can a manufacturer charge customer teams", "Power unit maximum supply price"),
        ("what is the price of an engine", "Power unit maximum supply price"),
        ("does advertising count towards the cost cap", "Marketing Activities"),
        ("do travel costs count towards the budget cap", "Excluded Costs"),
        ("is the driver's salary left out of the cost cap", "Excluded Costs"),
        ("how many tellings-off before a grid penalty", "reprimand"),
        ("can a car go backwards in the pits", "reversed"),
        ("what if the car stalls on the warm-up lap", "formation lap"),
        ("what if a team changes its driver mid season", "driver is replaced"),
        ("how early must a team say who will drive", "drivers nominated"),
        ("how fast must the engine react to the throttle", "accelerator pedal"),
        ("can they open the rear wing in the rain", "Driver Adjustable Bodywork"),
        ("why do the cars make sparks", "Skid"),
        ("which spec parts are on the car", "Standard Supply Component"),
        ("how much water can the driver drink", "drinking fluid"),
        ("can someone with ties to a team be the judge", "conflict of interest"),
        ("is a cost cap verdict made public", "publish"),
    ],
)
def test_everyday_words_bring_in_the_rulebooks(question, term):
    assert term in expand(question)
    assert expand(question).startswith(question)  # the question keeps its own words


def test_words_inside_other_words_are_left_alone():
    assert official_terms("Is the steamroller softened by the MGU-K?") == []


def test_official_terms_already_in_the_question_are_not_repeated():
    assert official_terms("How many races does the Championship season have?") == []


def test_question_without_everyday_words_is_searched_as_it_is():
    asked = "What is the maximum distance between XF = 0 and XR = 0?"
    assert expand(asked) == asked


def test_retriever_searches_with_the_expanded_question():
    class Spy:
        name = "hybrid"

        def search(self, query, k=5):
            self.query, self.k = query, k
            return []

    spy = Spy()
    retriever = GlossaryRetriever(spy)
    retriever.search("car weight", k=3)
    assert (retriever.name, spy.k, spy.query) == ("hybrid", 3, "car weight (mass)")


def test_a_recovered_car_is_not_recovered_energy():
    assert "Recharge" not in expand("Can a recovered car rejoin the race?")


def test_words_with_another_meaning_bring_in_nothing_wrong():
    assert "reversed" not in expand("Can the leader back up the pack before a restart?")
    assert "conflict of interest" not in expand("Who sets the brake bias?")


def test_testing_means_current_cars_unless_the_question_names_others():
    # The eval caught this: the extra words pushed the right article from 2nd place to 11th.
    assert "Testing of Current Car" in expand("How many days of testing are there?")
    assert "Current Car" not in expand("How many cars on a day of testing previous cars (TPC)?")


def test_an_advert_on_a_car_is_not_about_money():
    assert "Marketing Activities" not in expand("Can a team put adverts on its car?")
    assert "Excluded Costs" not in expand("How much is the cost cap?")


@pytest.mark.parametrize("asked", ["How many MGU-Ks?", "How many MGU-K's?", "how many mgu-ks?"])
def test_plural_abbreviations_match_the_rulebooks(asked):
    assert re.search(r"MGU-K(?![\w-])", expand(asked))
    assert expand("Which PUs and DRS flaps?").startswith("Which PU and DRS flaps?")
