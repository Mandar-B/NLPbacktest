from __future__ import annotations

from collections.abc import Iterable


def sma(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = []
    window_sum = 0.0
    for index, value in enumerate(values):
        window_sum += value
        if index >= period:
            window_sum -= values[index - period]
        if index + 1 >= period:
            result.append(window_sum / period)
        else:
            result.append(None)
    return result


def ema(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = []
    multiplier = 2 / (period + 1)
    prev_ema: float | None = None
    for index, value in enumerate(values):
        if index + 1 < period:
            result.append(None)
            continue
        if prev_ema is None:
            seed = sum(values[index + 1 - period : index + 1]) / period
            prev_ema = seed
        else:
            prev_ema = ((value - prev_ema) * multiplier) + prev_ema
        result.append(prev_ema)
    return result


def rsi(values: list[float], period: int) -> list[float | None]:
    if period <= 0:
        raise ValueError("RSI period must be positive")
    result: list[float | None] = [None]
    gains: list[float] = []
    losses: list[float] = []

    for index in range(1, len(values)):
        delta = values[index] - values[index - 1]
        gains.append(max(delta, 0.0))
        losses.append(abs(min(delta, 0.0)))

        if index < period:
            result.append(None)
            continue

        if index == period:
            avg_gain = sum(gains[-period:]) / period
            avg_loss = sum(losses[-period:]) / period
        else:
            avg_gain = ((avg_gain * (period - 1)) + gains[-1]) / period
            avg_loss = ((avg_loss * (period - 1)) + losses[-1]) / period

        if avg_loss == 0:
            result.append(100.0)
            continue
        rs = avg_gain / avg_loss
        result.append(100 - (100 / (1 + rs)))

    return result


def annualized_sharpe(returns: Iterable[float], periods_per_year: int = 252) -> float:
    returns_list = list(returns)
    if len(returns_list) < 2:
        return 0.0
    mean_return = sum(returns_list) / len(returns_list)
    variance = sum((item - mean_return) ** 2 for item in returns_list) / (len(returns_list) - 1)
    if variance <= 0:
        return 0.0
    std_dev = variance ** 0.5
    return (mean_return / std_dev) * (periods_per_year ** 0.5)
