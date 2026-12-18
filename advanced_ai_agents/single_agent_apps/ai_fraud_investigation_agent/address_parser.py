"""Normalize ordinary street prefixes for parcel address lookup."""

import re


_DIRECTIONS = {
    'NORTH':'N', 'SOUTH':'S', 'EAST':'E', 'WEST':'W',
    'NORTHEAST':'NE', 'NORTHWEST':'NW', 'SOUTHEAST':'SE', 'SOUTHWEST':'SW',
}
_COMPASS_WORDS = set(_DIRECTIONS)
_DIRECTIONS.update({value:value for value in tuple(_DIRECTIONS.values())})
_SUFFIXES = {
    'STREET':'ST', 'AVENUE':'AVE', 'ROAD':'RD', 'DRIVE':'DR',
    'BOULEVARD':'BLVD', 'PLACE':'PL', 'COURT':'CT', 'LANE':'LN',
    'WAY':'WAY', 'CIRCLE':'CIR', 'TRAIL':'TRL', 'PARKWAY':'PKWY',
    'HIGHWAY':'HWY',
}
_SUFFIXES.update({value:value for value in tuple(_SUFFIXES.values())})


def parse_address(address: str) -> dict[str, str]:
    tokens = address.split(',')[0].strip().upper().split()
    if not tokens:
        return {}
    result = {}
    if re.fullmatch(r'\d+\w*', tokens[0]):
        result['house'] = tokens.pop(0)
    for index, token in enumerate(tokens):
        if token.startswith('#') or token.rstrip('.') in {'APT', 'APARTMENT', 'SUITE', 'STE', 'UNIT'}:
            tokens = tokens[:index]
            break
    # Compass-named streets include SOUTH BLVD, WEST END AVE, and SOUTH SHORE DR.
    named_street = (
        len(tokens) > 1 and tokens[0].rstrip('.') in _COMPASS_WORDS
        and (tokens[1].rstrip('.') in _SUFFIXES or tokens[1] in {'END', 'SHORE'})
    )
    if tokens and tokens[0].rstrip('.') in _DIRECTIONS and not named_street:
        result['direction'] = _DIRECTIONS[tokens.pop(0).rstrip('.')]
    for index in range(len(tokens) - 1, 0, -1):
        suffix = _SUFFIXES.get(tokens[index].rstrip('.'))
        if suffix:
            result['suffix'] = suffix
            tokens = tokens[:index]
            break
    result['street'] = ' '.join(tokens)
    return result
