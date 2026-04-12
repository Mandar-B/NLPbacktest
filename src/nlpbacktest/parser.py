from __future__ import annotations

import re

from nlpbacktest.models import Condition, IndicatorSpec, StrategySpec
from nlpbacktest.symbols import normalize_symbol_names_in_text
from nlpbacktest.universes import UNIVERSE_ALIAS_PATTERN, resolve_universe_alias

NUMBER_WORDS = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
}

PAIR_LONG_PATTERN = re.compile(
    r"long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?ratio\s+z-?score\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+below\s+(?P<entry>-?\d+(?:\.\d+)?)"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?ratio\s+z-?score\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+above\s+(?P<exit_value>-?\d+(?:\.\d+)?))",
    re.IGNORECASE,
)
PAIR_SHORT_PATTERN = re.compile(
    r"short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?ratio\s+z-?score\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+above\s+(?P<entry>-?\d+(?:\.\d+)?)"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?ratio\s+z-?score\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+below\s+(?P<exit_value>-?\d+(?:\.\d+)?))",
    re.IGNORECASE,
)
PAIR_MOMENTUM_LONG_PATTERN = re.compile(
    r"long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?ratio\s+momentum\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+above\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?ratio\s+momentum\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+below\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
PAIR_MOMENTUM_SHORT_PATTERN = re.compile(
    r"short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?ratio\s+momentum\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+below\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?ratio\s+momentum\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+above\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
PAIR_SPREAD_LONG_PATTERN = re.compile(
    r"long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?spread\s+z-?score\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+below\s+(?P<entry>-?\d+(?:\.\d+)?)"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?spread\s+z-?score\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+above\s+(?P<exit_value>-?\d+(?:\.\d+)?))",
    re.IGNORECASE,
)
PAIR_SPREAD_SHORT_PATTERN = re.compile(
    r"short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?spread\s+z-?score\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+above\s+(?P<entry>-?\d+(?:\.\d+)?)"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?spread\s+z-?score\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+below\s+(?P<exit_value>-?\d+(?:\.\d+)?))",
    re.IGNORECASE,
)
PAIR_SPREAD_MOMENTUM_LONG_PATTERN = re.compile(
    r"long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?spread\s+momentum\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+above\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?spread\s+momentum\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+below\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
PAIR_SPREAD_MOMENTUM_SHORT_PATTERN = re.compile(
    r"short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?spread\s+momentum\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+below\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?spread\s+momentum\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+above\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
PAIR_RATIO_BOLLINGER_LONG_PATTERN = re.compile(
    r"long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?ratio\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+below\s+the\s+lower\s+bollinger\s+band(?:\s+using\s+(?P<std>\d+(?:\.\d+)?)\s+standard\s+deviations?)?"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:the\s+)?(?:ratio\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+crosses\s+above\s+the\s+middle\s+band)",
    re.IGNORECASE,
)
PAIR_RATIO_BOLLINGER_SHORT_PATTERN = re.compile(
    r"short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?ratio\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+above\s+the\s+upper\s+bollinger\s+band(?:\s+using\s+(?P<std>\d+(?:\.\d+)?)\s+standard\s+deviations?)?"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:the\s+)?(?:ratio\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+crosses\s+below\s+the\s+middle\s+band)",
    re.IGNORECASE,
)
PAIR_SPREAD_BOLLINGER_LONG_PATTERN = re.compile(
    r"long\s+(?P<base>[A-Z]+)\s+and\s+short\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?spread\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+below\s+the\s+lower\s+bollinger\s+band(?:\s+using\s+(?P<std>\d+(?:\.\d+)?)\s+standard\s+deviations?)?"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:the\s+)?(?:spread\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+crosses\s+above\s+the\s+middle\s+band)",
    re.IGNORECASE,
)
PAIR_SPREAD_BOLLINGER_SHORT_PATTERN = re.compile(
    r"short\s+(?P<base>[A-Z]+)\s+and\s+long\s+(?P<quote>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?spread\s+of\s+(?P<left>[A-Z]+)\s+and\s+(?P<right>[A-Z]+)\s+is\s+above\s+the\s+upper\s+bollinger\s+band(?:\s+using\s+(?P<std>\d+(?:\.\d+)?)\s+standard\s+deviations?)?"
    r"(?:\.|$)\s*(?P<exit>(?:exit|close)\s+when\s+(?:the\s+)?(?:spread\s+of\s+(?P<exit_left>[A-Z]+)\s+and\s+(?P<exit_right>[A-Z]+)|it)\s+crosses\s+below\s+the\s+middle\s+band)",
    re.IGNORECASE,
)
RELATIVE_STRENGTH_LONG_PATTERN = re.compile(
    r"buy\s+(?P<trade>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?relative\s+strength\s+of\s+(?P<left>[A-Z]+)\s+versus\s+(?P<right>[A-Z]+)\s+is\s+above\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:sell|exit)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?relative\s+strength\s+of\s+(?P<exit_left>[A-Z]+)\s+versus\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+below\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
RELATIVE_STRENGTH_SHORT_PATTERN = re.compile(
    r"short\s+(?P<trade>[A-Z]+)\s+when\s+(?:the\s+)?(?:(?P<period>\d+)\s+day\s+)?relative\s+strength\s+of\s+(?P<left>[A-Z]+)\s+versus\s+(?P<right>[A-Z]+)\s+is\s+below\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:cover|exit\s+short)\s+when\s+(?:(?:the\s+)?(?:(?P<exit_period>\d+)\s+day\s+)?relative\s+strength\s+of\s+(?P<exit_left>[A-Z]+)\s+versus\s+(?P<exit_right>[A-Z]+)|it)\s+is\s+above\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
LEADER_LAGGARD_LONG_PATTERN = re.compile(
    r"buy\s+(?P<trade>[A-Z]+)\s+when\s+(?P<leader>[A-Z]+)\s+leads\s+(?P<laggard>[A-Z]+)\s+over\s+(?P<period>\d+)\s+days?\s+by\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:sell|exit)\s+when\s+it\s+falls\s+below\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
LEADER_LAGGARD_SHORT_PATTERN = re.compile(
    r"short\s+(?P<trade>[A-Z]+)\s+when\s+(?P<leader>[A-Z]+)\s+leads\s+(?P<laggard>[A-Z]+)\s+over\s+(?P<period>\d+)\s+days?\s+by\s+less\s+than\s+(?P<entry>-?\d+(?:\.\d+)?)%"
    r"(?:\.|$)\s*(?P<exit>(?:cover|exit\s+short)\s+when\s+it\s+rises\s+above\s+(?P<exit_value>-?\d+(?:\.\d+)?)%)",
    re.IGNORECASE,
)
DCA_SHARES_PATTERN = re.compile(
    r"buy\s+(?P<amount>\d+(?:\.\d+)?)\s+shares?\s+of\s+(?P<symbol>[A-Z]+)\s+every\s+(?P<frequency>trading\s+day|day|daily|week|weekly|month|monthly)"
    r"(?:\s+starting\s+(?:in|on)\s+(?P<start>\d{4}(?:-\d{2}-\d{2})?))?"
    r"(?:\s+and\s+hold)?",
    re.IGNORECASE,
)
DCA_DOLLARS_PATTERN = re.compile(
    r"invest\s+\$?(?P<amount>\d+(?:\.\d+)?)\s+(?:into|in)\s+(?P<symbol>[A-Z]+)\s+every\s+(?P<frequency>trading\s+day|day|daily|week|weekly|month|monthly)"
    r"(?:\s+starting\s+(?:in|on)\s+(?P<start>\d{4}(?:-\d{2}-\d{2})?))?"
    r"(?:\s+and\s+hold)?",
    re.IGNORECASE,
)
RANKING_PATTERN = re.compile(
    r"buy\s+top\s+(?P<count>\d+)\s+strongest\s+of\s+(?P<universe>[A-Z,\s]+)\s+each\s+(?P<freq>week|month|weekly|monthly)\s+based\s+on\s+(?P<period>\d+)\s+day\s+momentum",
    re.IGNORECASE,
)
LONG_SHORT_RANKING_PATTERN = re.compile(
    r"buy\s+top\s+(?P<top>\d+)\s+and\s+short\s+bottom\s+(?P<bottom>\d+)\s+of\s+(?P<universe>[A-Z,\s]+)\s+each\s+(?P<freq>week|month|weekly|monthly)\s+based\s+on\s+(?P<period>\d+)\s+day\s+momentum",
    re.IGNORECASE,
)
BASKET_GREEN_OPEN_PATTERN = re.compile(
    rf"buy\s+(?P<universe>{UNIVERSE_ALIAS_PATTERN})\s+(?:every\s+time\s+)?(?:it|they)\s+opens?\s+in\s+the\s+green\s+(?P<days>\d+)\s+days?\s+in\s+a\s+row"
    r"(?:\.|$)(?:\s*(?P<exit>(?:sell|exit)\s+when\s+(?:it|they|any\s+asset)\s+opens?\s+in\s+the\s+red\s+(?P<exit_days>\d+)\s+days?\s+in\s+a\s+row))?",
    re.IGNORECASE,
)
BASKET_GREEN_DAY_PATTERN = re.compile(
    rf"buy\s+(?P<universe>{UNIVERSE_ALIAS_PATTERN})\s+(?:every\s+time\s+)?(?:it|they)\s+has?\s+(?P<days>\d+)\s+green\s+days?\s+in\s+a\s+row"
    r"(?:\.|$)(?:\s*(?P<exit>(?:sell|exit)\s+when\s+(?:it|they|any\s+asset)\s+has?\s+(?P<exit_days>\d+)\s+red\s+days?\s+in\s+a\s+row))?",
    re.IGNORECASE,
)
SINGLE_ASSET_GREEN_OPEN_PATTERN = re.compile(
    r"buy\s+(?P<symbol>[A-Z]+)\s+(?:when|after)\s+(?:it\s+)?opens?\s+in\s+the\s+(?P<color>green|red)\s+(?P<days>\d+)\s+days?\s+in\s+a\s+row"
    r"(?:\.|$)(?:\s*(?P<exit>(?:sell|exit)\s+when\s+(?:it\s+)?opens?\s+in\s+the\s+(?P<exit_color>green|red)\s+(?P<exit_days>\d+)\s+days?\s+in\s+a\s+row))?",
    re.IGNORECASE,
)
SINGLE_ASSET_GREEN_DAY_PATTERN = re.compile(
    r"buy\s+(?P<symbol>[A-Z]+)\s+(?:when|after)\s+(?:it\s+)?(?:"
    r"is\s+in\s+the\s+(?P<color_a>green|red)\s+(?P<days_a>\d+)\s+days?\s+in\s+a\s+row|"
    r"has\s+(?P<days_b>\d+)\s+(?P<color_b>green|red)\s+days?\s+in\s+a\s+row"
    r")"
    r"(?:\.|$)(?:\s*(?P<exit>(?:sell|exit)\s+when\s+(?:it\s+)?(?:"
    r"is\s+in\s+the\s+(?P<exit_color_a>green|red)\s+(?P<exit_days_a>\d+)\s+days?\s+in\s+a\s+row|"
    r"has\s+(?P<exit_days_b>\d+)\s+(?P<exit_color_b>green|red)\s+days?\s+in\s+a\s+row"
    r")))?",
    re.IGNORECASE,
)
BUY_AND_HOLD_LONG_PATTERN = re.compile(
    r"(?:(?:buy|go\s+long|long)\s+)(?P<symbols>[A-Z][A-Z\-\.]+(?:\s*,\s*[A-Z][A-Z\-\.]+)*(?:\s+and\s+[A-Z][A-Z\-\.]+)?)(?:\s+(?:(?:on\s+)?day\s+(?:one|1)|at\s+the\s+start|from\s+the\s+start|from\s+day\s+(?:one|1)))?\s+and\s+hold(?:\s+until\s+the\s+end)?",
    re.IGNORECASE,
)
BUY_AND_HOLD_SHORT_PATTERN = re.compile(
    r"(?:(?:short|go\s+short)\s+)(?P<symbols>[A-Z][A-Z\-\.]+(?:\s*,\s*[A-Z][A-Z\-\.]+)*(?:\s+and\s+[A-Z][A-Z\-\.]+)?)(?:\s+(?:(?:on\s+)?day\s+(?:one|1)|at\s+the\s+start|from\s+the\s+start|from\s+day\s+(?:one|1)))?\s+and\s+hold(?:\s+until\s+the\s+end)?",
    re.IGNORECASE,
)
POLITICIAN_COPY_PATTERN = re.compile(
    r"(?:(?:copy|track|follow|replicate)\s+)(?P<name>[A-Z][A-Z\s\.'-]+?)(?:'s)?\s+(?P<action>buys?|purchases?|moves?|trades?)"
    r"(?:\s+(?P<delay>\d+)\s+trading\s+days?\s+after\s+disclosure)?"
    r"(?:\s+and\s+hold\s+for\s+(?P<hold>\d+)\s+days?)?",
    re.IGNORECASE,
)
NEWS_KEYWORD_PATTERN = re.compile(
    r"buy\s+(?P<symbol>[A-Z]+)\s+when\s+(?:(?P<sentiment>positive|negative)\s+)?news\s+mentions?\s+of\s+(?P<keyword>[A-Z0-9][A-Z0-9\s\-']*?)\s+are\s+above\s+(?P<threshold>\d+(?:\.\d+)?)x\s+(?:their|the)\s+(?P<lookback>\d+)\s+day\s+average"
    r"(?:\.|$)\s*(?:(?:sell\s+after|hold\s+for)\s+(?P<hold>\d+)\s+days?)?",
    re.IGNORECASE,
)
LONG_SECTION_PATTERN = re.compile(
    r"(?P<entry>(?:buy|enter long).+?)(?:\.|$)\s*(?P<exit>(?:sell|exit).+?)(?:\.|$)",
    re.IGNORECASE,
)
SHORT_SECTION_PATTERN = re.compile(
    r"(?P<entry>(?:short|enter short).+?)(?:\.|$)\s*(?P<exit>(?:cover|exit short).+?)(?:\.|$)",
    re.IGNORECASE,
)


def parse_strategy(text: str) -> StrategySpec:
    cleaned = normalize_symbol_names_in_text(" ".join(text.strip().split()))
    for word, numeral in NUMBER_WORDS.items():
        cleaned = re.sub(rf"\b{word}\b", numeral, cleaned, flags=re.IGNORECASE)
    if not cleaned:
        raise ValueError("Strategy text is empty")

    stop_loss_pct = _extract_percent_directive(cleaned, r"stop\s+loss\s+(?:at|of)?\s*(?P<value>\d+(?:\.\d+)?)%")
    take_profit_pct = _extract_percent_directive(cleaned, r"take\s+profit\s+(?:at|of)?\s*(?P<value>\d+(?:\.\d+)?)%")
    max_holding_days = _extract_days_directive(cleaned, r"hold\s+for\s+(?P<value>\d+)\s+days?")
    hedge_ratio_period = _extract_days_directive(cleaned, r"using\s+(?P<value>\d+)\s+day\s+rolling\s+hedge\s+ratio")

    core_text = _remove_directives(cleaned)
    ranking_strategy = _parse_ranking_strategy(core_text, cleaned)
    if ranking_strategy is not None:
        return ranking_strategy

    basket_strategy = _parse_basket_strategy(core_text, cleaned)
    if basket_strategy is not None:
        return basket_strategy

    politician_copy_strategy = _parse_politician_copy_strategy(core_text, cleaned, max_holding_days=max_holding_days)
    if politician_copy_strategy is not None:
        return politician_copy_strategy

    news_keyword_strategy = _parse_news_keyword_strategy(core_text, cleaned, max_holding_days=max_holding_days)
    if news_keyword_strategy is not None:
        return news_keyword_strategy

    buy_and_hold_strategy = _parse_buy_and_hold_strategy(core_text, cleaned)
    if buy_and_hold_strategy is not None:
        return buy_and_hold_strategy

    single_asset_pattern_strategy = _parse_single_asset_pattern_strategy(
        core_text,
        cleaned,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        max_holding_days=max_holding_days,
    )
    if single_asset_pattern_strategy is not None:
        return single_asset_pattern_strategy

    dca_strategy = _parse_dca_strategy(core_text, cleaned)
    if dca_strategy is not None:
        return dca_strategy

    relative_strength_strategy = _parse_relative_strength_strategy(core_text, cleaned, max_holding_days)
    if relative_strength_strategy is not None:
        return relative_strength_strategy

    leader_laggard_strategy = _parse_leader_laggard_strategy(core_text, cleaned, max_holding_days)
    if leader_laggard_strategy is not None:
        return leader_laggard_strategy

    pair_strategy = _parse_pairs_strategy(core_text, cleaned, max_holding_days, hedge_ratio_period)
    if pair_strategy is not None:
        return pair_strategy

    long_match = LONG_SECTION_PATTERN.search(core_text)
    short_match = SHORT_SECTION_PATTERN.search(core_text)
    if long_match is None and short_match is None:
        raise ValueError(
            "Could not find both entry and exit instructions. Use phrases like "
            "'Buy when ... Sell when ...', 'Short when ... Cover when ...', or "
            "'Long AAPL and short SPY when the 20 day ratio z-score of AAPL and SPY is below -2. Exit when it is above 0.'"
        )

    long_entry_conditions: list[Condition] = []
    long_exit_conditions: list[Condition] = []
    short_entry_conditions: list[Condition] = []
    short_exit_conditions: list[Condition] = []

    if long_match is not None:
        long_entry_conditions = _parse_conditions(_strip_prefix(long_match.group("entry")), separator="and")
        long_exit_conditions = _parse_conditions(_strip_prefix(long_match.group("exit")), separator="or")

    if short_match is not None:
        short_entry_conditions = _parse_conditions(_strip_prefix(short_match.group("entry")), separator="and")
        short_exit_conditions = _parse_conditions(_strip_prefix(short_match.group("exit")), separator="or")

    side = "both" if long_match is not None and short_match is not None else "long" if long_match is not None else "short"
    entry_conditions = long_entry_conditions if side == "long" else short_entry_conditions if side == "short" else []
    exit_conditions = long_exit_conditions if side == "long" else short_exit_conditions if side == "short" else []

    return StrategySpec(
        raw_text=cleaned,
        entry_conditions=entry_conditions,
        exit_conditions=exit_conditions,
        side=side,
        long_entry_conditions=long_entry_conditions,
        long_exit_conditions=long_exit_conditions,
        short_entry_conditions=short_entry_conditions,
        short_exit_conditions=short_exit_conditions,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        max_holding_days=max_holding_days,
    )


def _strip_prefix(text: str) -> str:
    return re.sub(
        r"^(buy|enter long|sell|exit|short|enter short|cover|exit short)\s+(when|if)\s+",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()


def _extract_percent_directive(text: str, pattern: str) -> float | None:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None
    return float(match.group("value"))


def _extract_days_directive(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None
    return int(match.group("value"))


def _remove_directives(text: str) -> str:
    patterns = [
        r"(?:and\s+)?stop\s+loss\s+(?:at|of)?\s*\d+(?:\.\d+)?%",
        r"(?:and\s+)?take\s+profit\s+(?:at|of)?\s*\d+(?:\.\d+)?%",
        r"(?:and\s+)?hold\s+for\s+\d+\s+days?",
        r"(?:and\s+)?using\s+\d+\s+day\s+rolling\s+hedge\s+ratio",
        r"(?:with|and|keep)\s+\d+(?:\.\d+)?%\s+cash\s+buffer",
        r"(?:with|and)\s+max(?:imum)?\s+(?:position\s+)?(?:of\s+)?\d+(?:\.\d+)?%\s+per\s+name",
    ]
    cleaned = text
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+\.", ".", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _parse_conditions(text: str, separator: str) -> list[Condition]:
    split_pattern = r"\s+and\s+" if separator == "and" else r"\s+or\s+"
    fragments = re.split(split_pattern, text, flags=re.IGNORECASE)
    conditions = [_parse_condition(fragment.strip(" .")) for fragment in fragments if fragment.strip()]
    return conditions


def _parse_condition(text: str) -> Condition:
    patterns: list[tuple[str, str]] = [
        (
            r"^(?P<left>.+?)\s+crosses\s+above\s+(?P<right>.+)$",
            "crosses_above",
        ),
        (
            r"^(?P<left>.+?)\s+crosses\s+below\s+(?P<right>.+)$",
            "crosses_below",
        ),
        (
            r"^(?P<left>.+?)\s+is\s+above\s+(?P<right>.+)$",
            "above",
        ),
        (
            r"^(?P<left>.+?)\s+is\s+below\s+(?P<right>.+)$",
            "below",
        ),
        (
            r"^(?P<left>.+?)\s+above\s+(?P<right>.+)$",
            "above",
        ),
        (
            r"^(?P<left>.+?)\s+below\s+(?P<right>.+)$",
            "below",
        ),
    ]

    for pattern, comparator in patterns:
        match = re.match(pattern, text, re.IGNORECASE)
        if match:
            left = _parse_operand(match.group("left"))
            right = _parse_operand(match.group("right"))
            return Condition(left=left, comparator=comparator, right=right)
    raise ValueError(
        f"Unsupported condition: {text}. Supported forms include "
        "'SMA crosses above SMA', 'RSI is below 30', and pair templates using ratio/spread z-score or momentum."
    )


def _parse_operand(text: str) -> IndicatorSpec | float:
    cleaned = text.strip().lower()
    cleaned = re.sub(r"^(the)\s+", "", cleaned)

    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return float(cleaned)

    if cleaned == "close" or cleaned == "closing price":
        return IndicatorSpec(kind="close")

    if cleaned == "rsi":
        return IndicatorSpec(kind="rsi", period=14)

    indicator_match = re.fullmatch(r"(?P<period>\d+)\s*day\s*(?P<kind>sma|ema|rsi)", cleaned)
    if indicator_match:
        return IndicatorSpec(
            kind=indicator_match.group("kind"),
            period=int(indicator_match.group("period")),
        )

    indicator_match = re.fullmatch(r"(?P<kind>rsi|sma|ema)\s*\(?(?P<period>\d+)\)?", cleaned)
    if indicator_match:
        return IndicatorSpec(
            kind=indicator_match.group("kind"),
            period=int(indicator_match.group("period")),
        )

    raise ValueError(f"Unsupported operand: {text}")


def _parse_pairs_strategy(
    core_text: str,
    raw_text: str,
    max_holding_days: int | None,
    hedge_ratio_period: int | None,
) -> StrategySpec | None:
    long_match = PAIR_LONG_PATTERN.search(core_text)
    short_match = PAIR_SHORT_PATTERN.search(core_text)
    momentum_long_match = PAIR_MOMENTUM_LONG_PATTERN.search(core_text)
    momentum_short_match = PAIR_MOMENTUM_SHORT_PATTERN.search(core_text)
    spread_long_match = PAIR_SPREAD_LONG_PATTERN.search(core_text)
    spread_short_match = PAIR_SPREAD_SHORT_PATTERN.search(core_text)
    spread_momentum_long_match = PAIR_SPREAD_MOMENTUM_LONG_PATTERN.search(core_text)
    spread_momentum_short_match = PAIR_SPREAD_MOMENTUM_SHORT_PATTERN.search(core_text)
    ratio_bollinger_long_match = PAIR_RATIO_BOLLINGER_LONG_PATTERN.search(core_text)
    ratio_bollinger_short_match = PAIR_RATIO_BOLLINGER_SHORT_PATTERN.search(core_text)
    spread_bollinger_long_match = PAIR_SPREAD_BOLLINGER_LONG_PATTERN.search(core_text)
    spread_bollinger_short_match = PAIR_SPREAD_BOLLINGER_SHORT_PATTERN.search(core_text)
    match = (
        long_match
        or short_match
        or momentum_long_match
        or momentum_short_match
        or spread_long_match
        or spread_short_match
        or spread_momentum_long_match
        or spread_momentum_short_match
        or ratio_bollinger_long_match
        or ratio_bollinger_short_match
        or spread_bollinger_long_match
        or spread_bollinger_short_match
    )
    if match is None:
        return None

    base = match.group("base").upper()
    quote = match.group("quote").upper()
    left = match.group("left").upper()
    right = match.group("right").upper()
    if (base, quote) != (left, right):
        raise ValueError("Pairs strategy symbols must match between the trade instruction and the ratio z-score condition")

    exit_left = match.groupdict().get("exit_left")
    exit_right = match.groupdict().get("exit_right")
    if exit_left and exit_right and (exit_left.upper(), exit_right.upper()) != (base, quote):
        raise ValueError("Pairs strategy exit symbols must match the entry pair")

    period = int(match.group("period") or match.groupdict().get("exit_period") or 20)
    side = "long" if (
        long_match is not None
        or momentum_long_match is not None
        or spread_long_match is not None
        or spread_momentum_long_match is not None
        or ratio_bollinger_long_match is not None
        or spread_bollinger_long_match is not None
    ) else "short"
    if long_match is not None or short_match is not None:
        signal_kind = "ratio_zscore"
    elif momentum_long_match is not None or momentum_short_match is not None:
        signal_kind = "ratio_momentum"
    elif spread_long_match is not None or spread_short_match is not None:
        signal_kind = "spread_zscore"
    elif spread_momentum_long_match is not None or spread_momentum_short_match is not None:
        signal_kind = "spread_momentum"
    elif ratio_bollinger_long_match is not None or ratio_bollinger_short_match is not None:
        signal_kind = "ratio_bollinger"
    elif spread_bollinger_long_match is not None or spread_bollinger_short_match is not None:
        signal_kind = "spread_bollinger"
    else:
        signal_kind = "spread_momentum"
    stddev = float(match.groupdict().get("std") or 2.0)
    if "bollinger" in signal_kind:
        entry_threshold = -stddev if side == "long" else stddev
        exit_threshold = 0.0
    else:
        entry_threshold = float(match.group("entry"))
        exit_threshold = float(match.group("exit_value"))

    return StrategySpec(
        raw_text=raw_text,
        strategy_type="pairs",
        side=side,
        max_holding_days=max_holding_days,
        pair_base_symbol=base,
        pair_quote_symbol=quote,
        pair_signal_kind=signal_kind,
        pair_zscore_period=period,
        pair_entry_zscore=entry_threshold,
        pair_exit_zscore=exit_threshold,
        pair_bollinger_stddev=stddev if "bollinger" in signal_kind else None,
        pair_hedge_ratio_period=hedge_ratio_period,
    )


def _parse_relative_strength_strategy(
    core_text: str,
    raw_text: str,
    max_holding_days: int | None,
) -> StrategySpec | None:
    long_match = RELATIVE_STRENGTH_LONG_PATTERN.search(core_text)
    short_match = RELATIVE_STRENGTH_SHORT_PATTERN.search(core_text)
    match = long_match or short_match
    if match is None:
        return None
    trade_symbol = match.group("trade").upper()
    left = match.group("left").upper()
    right = match.group("right").upper()
    if trade_symbol != left:
        raise ValueError("Relative-strength strategy trade symbol must match the first symbol in the signal")
    exit_left = match.groupdict().get("exit_left")
    exit_right = match.groupdict().get("exit_right")
    if exit_left and exit_right and (exit_left.upper(), exit_right.upper()) != (left, right):
        raise ValueError("Relative-strength strategy exit symbols must match the entry symbols")
    period = int(match.group("period") or match.groupdict().get("exit_period") or 20)
    entry_threshold = float(match.group("entry"))
    exit_threshold = float(match.group("exit_value"))
    side = "long" if long_match is not None else "short"
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="relative_strength",
        side=side,
        max_holding_days=max_holding_days,
        rs_trade_symbol=trade_symbol,
        rs_reference_symbol=right,
        rs_signal_kind="relative_strength",
        rs_period=period,
        rs_entry_threshold=entry_threshold,
        rs_exit_threshold=exit_threshold,
    )


def _parse_ranking_strategy(core_text: str, raw_text: str) -> StrategySpec | None:
    cash_buffer_pct = _extract_percent_directive(
        raw_text,
        r"(?:with|and|keep)\s+(?P<value>\d+(?:\.\d+)?)%\s+cash\s+buffer",
    )
    max_position_pct = _extract_percent_directive(
        raw_text,
        r"(?:with|and)\s+max(?:imum)?\s+(?:position\s+)?(?:of\s+)?(?P<value>\d+(?:\.\d+)?)%\s+per\s+name",
    )

    long_short_match = LONG_SHORT_RANKING_PATTERN.search(core_text)
    if long_short_match is not None:
        universe = [item.strip().upper() for item in long_short_match.group("universe").split(",") if item.strip()]
        if len(universe) < 2:
            raise ValueError("Ranking strategy requires at least two symbols in the universe")
        frequency = long_short_match.group("freq").lower()
        rebalance_frequency = "monthly" if frequency in {"month", "monthly"} else "weekly"
        top_n = int(long_short_match.group("top"))
        bottom_n = int(long_short_match.group("bottom"))
        if top_n <= 0 or bottom_n <= 0 or (top_n + bottom_n) > len(universe):
            raise ValueError("Ranking long-short counts must fit within the universe size")
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="ranking",
            side="both",
            ranking_universe=universe,
            ranking_period=int(long_short_match.group("period")),
            ranking_top_n=top_n,
            ranking_bottom_n=bottom_n,
            ranking_rebalance_frequency=rebalance_frequency,
            ranking_cash_buffer_pct=cash_buffer_pct,
            ranking_max_position_pct=max_position_pct,
        )

    match = RANKING_PATTERN.search(core_text)
    if match is None:
        return None
    universe = [item.strip().upper() for item in match.group("universe").split(",") if item.strip()]
    if len(universe) < 2:
        raise ValueError("Ranking strategy requires at least two symbols in the universe")
    frequency = match.group("freq").lower()
    rebalance_frequency = "monthly" if frequency in {"month", "monthly"} else "weekly"
    top_n = int(match.group("count"))
    if top_n <= 0 or top_n > len(universe):
        raise ValueError("Ranking strategy top count must be between 1 and the number of symbols in the universe")
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="ranking",
        side="long",
        ranking_universe=universe,
        ranking_period=int(match.group("period")),
        ranking_top_n=top_n,
        ranking_bottom_n=0,
        ranking_rebalance_frequency=rebalance_frequency,
        ranking_cash_buffer_pct=cash_buffer_pct,
        ranking_max_position_pct=max_position_pct,
    )


def _parse_dca_strategy(core_text: str, raw_text: str) -> StrategySpec | None:
    shares_match = DCA_SHARES_PATTERN.fullmatch(core_text.strip(" ."))
    if shares_match is not None:
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="dca",
            side="long",
            dca_symbol=shares_match.group("symbol").upper(),
            dca_frequency=_normalize_dca_frequency(shares_match.group("frequency")),
            dca_amount_mode="shares",
            dca_amount_value=float(shares_match.group("amount")),
            dca_start_date=_normalize_start_date(shares_match.group("start")),
        )

    dollars_match = DCA_DOLLARS_PATTERN.fullmatch(core_text.strip(" ."))
    if dollars_match is not None:
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="dca",
            side="long",
            dca_symbol=dollars_match.group("symbol").upper(),
            dca_frequency=_normalize_dca_frequency(dollars_match.group("frequency")),
            dca_amount_mode="dollars",
            dca_amount_value=float(dollars_match.group("amount")),
            dca_start_date=_normalize_start_date(dollars_match.group("start")),
        )
    return None


def _parse_basket_strategy(core_text: str, raw_text: str) -> StrategySpec | None:
    open_match = BASKET_GREEN_OPEN_PATTERN.search(core_text)
    if open_match is not None:
        canonical_alias, universe, _assumption = resolve_universe_alias(open_match.group("universe"))
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="basket_pattern",
            side="long",
            basket_alias=canonical_alias,
            basket_universe=universe,
            basket_signal_kind="open_green_streak",
            basket_streak_length=int(open_match.group("days")),
            basket_exit_signal_kind="open_red_streak" if open_match.group("exit_days") else None,
            basket_exit_streak_length=int(open_match.group("exit_days")) if open_match.group("exit_days") else None,
        )

    green_day_match = BASKET_GREEN_DAY_PATTERN.search(core_text)
    if green_day_match is not None:
        canonical_alias, universe, _assumption = resolve_universe_alias(green_day_match.group("universe"))
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="basket_pattern",
            side="long",
            basket_alias=canonical_alias,
            basket_universe=universe,
            basket_signal_kind="green_day_streak",
            basket_streak_length=int(green_day_match.group("days")),
            basket_exit_signal_kind="red_day_streak" if green_day_match.group("exit_days") else None,
            basket_exit_streak_length=int(green_day_match.group("exit_days")) if green_day_match.group("exit_days") else None,
        )
    return None


def _parse_single_asset_pattern_strategy(
    core_text: str,
    raw_text: str,
    *,
    stop_loss_pct: float | None,
    take_profit_pct: float | None,
    max_holding_days: int | None,
) -> StrategySpec | None:
    open_match = SINGLE_ASSET_GREEN_OPEN_PATTERN.search(core_text)
    if open_match is not None:
        signal_kind = "open_green_streak" if open_match.group("color").lower() == "green" else "open_red_streak"
        exit_signal_kind = None
        if open_match.group("exit_days"):
            exit_signal_kind = "open_green_streak" if open_match.group("exit_color").lower() == "green" else "open_red_streak"
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="single_asset_pattern",
            side="long",
            pattern_symbol=open_match.group("symbol").upper(),
            pattern_signal_kind=signal_kind,
            pattern_streak_length=int(open_match.group("days")),
            pattern_exit_signal_kind=exit_signal_kind,
            pattern_exit_streak_length=int(open_match.group("exit_days")) if open_match.group("exit_days") else None,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            max_holding_days=max_holding_days,
        )

    green_day_match = SINGLE_ASSET_GREEN_DAY_PATTERN.search(core_text)
    if green_day_match is not None:
        color = green_day_match.group("color_a") or green_day_match.group("color_b")
        days = green_day_match.group("days_a") or green_day_match.group("days_b")
        signal_kind = "green_day_streak" if str(color).lower() == "green" else "red_day_streak"
        exit_signal_kind = None
        exit_color = green_day_match.group("exit_color_a") or green_day_match.group("exit_color_b")
        exit_days = green_day_match.group("exit_days_a") or green_day_match.group("exit_days_b")
        if exit_days:
            exit_signal_kind = "green_day_streak" if str(exit_color).lower() == "green" else "red_day_streak"
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="single_asset_pattern",
            side="long",
            pattern_symbol=green_day_match.group("symbol").upper(),
            pattern_signal_kind=signal_kind,
            pattern_streak_length=int(str(days)),
            pattern_exit_signal_kind=exit_signal_kind,
            pattern_exit_streak_length=int(str(exit_days)) if exit_days else None,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            max_holding_days=max_holding_days,
        )
    return None


def _parse_buy_and_hold_strategy(core_text: str, raw_text: str) -> StrategySpec | None:
    long_match = BUY_AND_HOLD_LONG_PATTERN.fullmatch(core_text.strip(" ."))
    if long_match is not None:
        symbols = _parse_symbol_list(long_match.group("symbols"))
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="buy_and_hold",
            side="long",
            hold_symbol=symbols[0] if len(symbols) == 1 else None,
            hold_universe=symbols,
        )

    short_match = BUY_AND_HOLD_SHORT_PATTERN.fullmatch(core_text.strip(" ."))
    if short_match is not None:
        symbols = _parse_symbol_list(short_match.group("symbols"))
        return StrategySpec(
            raw_text=raw_text,
            strategy_type="buy_and_hold",
            side="short",
            hold_symbol=symbols[0] if len(symbols) == 1 else None,
            hold_universe=symbols,
        )
    return None


def _parse_politician_copy_strategy(
    core_text: str,
    raw_text: str,
    *,
    max_holding_days: int | None,
) -> StrategySpec | None:
    match = POLITICIAN_COPY_PATTERN.fullmatch(core_text.strip(" ."))
    if match is None:
        return None
    action_text = match.group("action").lower()
    action = "buy" if action_text.startswith(("buy", "purchase", "move", "trade")) else action_text
    name = " ".join(part.capitalize() for part in match.group("name").replace("'s", "").split())
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="politician_copy",
        side="long",
        politician_name=name,
        politician_trade_action=action,
        disclosure_delay_days=int(match.group("delay") or 1),
        max_holding_days=int(match.group("hold") or max_holding_days or 30),
    )


def _parse_news_keyword_strategy(
    core_text: str,
    raw_text: str,
    *,
    max_holding_days: int | None,
) -> StrategySpec | None:
    match = NEWS_KEYWORD_PATTERN.fullmatch(core_text.strip(" ."))
    if match is None:
        return None
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="news_keyword",
        side="long",
        news_symbol=match.group("symbol").upper(),
        news_keyword=" ".join(match.group("keyword").split()).strip(" '\""),
        news_lookback_days=int(match.group("lookback")),
        news_spike_threshold=float(match.group("threshold")),
        news_sentiment=(match.group("sentiment") or "any").lower(),
        news_entry_delay_days=1,
        max_holding_days=int(match.group("hold") or max_holding_days or 10),
    )


def _parse_symbol_list(text: str) -> list[str]:
    normalized = re.sub(r"\s+and\s+", ",", text.strip(), flags=re.IGNORECASE)
    items = [item.strip().upper() for item in normalized.split(",") if item.strip()]
    if not items:
        raise ValueError("No symbols found in symbol list")
    return items


def _normalize_dca_frequency(value: str) -> str:
    cleaned = value.lower().strip()
    if cleaned in {"trading day", "day", "daily"}:
        return "daily"
    if cleaned in {"week", "weekly"}:
        return "weekly"
    return "monthly"


def _normalize_start_date(value: str | None) -> str | None:
    if value is None:
        return None
    if re.fullmatch(r"\d{4}", value):
        return f"{value}-01-01"
    return value


def _parse_leader_laggard_strategy(
    core_text: str,
    raw_text: str,
    max_holding_days: int | None,
) -> StrategySpec | None:
    long_match = LEADER_LAGGARD_LONG_PATTERN.search(core_text)
    short_match = LEADER_LAGGARD_SHORT_PATTERN.search(core_text)
    match = long_match or short_match
    if match is None:
        return None
    trade_symbol = match.group("trade").upper()
    leader = match.group("leader").upper()
    laggard = match.group("laggard").upper()
    if trade_symbol != laggard:
        raise ValueError("Leader-laggard strategy trade symbol must be the lagging asset")
    side = "long" if long_match is not None else "short"
    return StrategySpec(
        raw_text=raw_text,
        strategy_type="leader_laggard",
        side=side,
        max_holding_days=max_holding_days,
        rs_trade_symbol=trade_symbol,
        rs_reference_symbol=leader,
        rs_signal_kind="relative_strength",
        rs_period=int(match.group("period")),
        rs_entry_threshold=float(match.group("entry")),
        rs_exit_threshold=float(match.group("exit_value")),
    )
