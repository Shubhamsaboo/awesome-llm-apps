"""Normalize ordinary street prefixes for parcel address lookup."""

import re


_DIRECTIONS = {
    'NORTH':'N', 'SOUTH':'S', 'EAST':'E', 'WEST':'W',
    'NORTHEAST':'NE', 'NORTHWEST':'NW', 'SOUTHEAST':'SE', 'SOUTHWEST':'SW',
}
_DIRECTIONS.update({value:value for value in tuple(_DIRECTIONS.values())})
_SUFFIXES = {
    'STREET':'ST', 'AVENUE':'AVE', 'ROAD':'RD', 'DRIVE':'DR',
    'BOULEVARD':'BLVD', 'PLACE':'PL', 'COURT':'CT', 'LANE':'LN',
    'WAY':'WAY', 'CIRCLE':'CIR', 'TRAIL':'TRL', 'PARKWAY':'PKWY',
}
_SUFFIXES.update({value:value for value in tuple(_SUFFIXES.values())})


def parse_address(address: str) -> dict[str, str]:
    tokens = address.split(',')[0].strip().upper().split()
    if not tokens:
        return {}
    result = {}
    if re.fullmatch(r'\d+\w*', tokens[0]):
        result['house'] = tokens.pop(0)
    if tokens and tokens[0].rstrip('.') in _DIRECTIONS:
        result['direction'] = _DIRECTIONS[tokens.pop(0).rstrip('.')]
    street = []
    for token in tokens:
        suffix = _SUFFIXES.get(token.rstrip('.'))
        # A leading "ST" or "AVENUE" can itself be part of a street name.
        if suffix and street:
            result['suffix'] = suffix
            break
        street.append(token)
    result['street'] = ' '.join(street)
    return result
