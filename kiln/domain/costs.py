def economics(price_minor: int, cost_minor: int, threshold_bps: int):
    if price_minor <= 0 or cost_minor < 0 or not 0 <= threshold_bps <= 10000:
        raise ValueError('Invalid economics')
    contribution = price_minor-cost_minor
    return contribution, contribution*10000//price_minor, contribution*10000 >= threshold_bps*price_minor
