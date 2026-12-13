from fractions import Fraction

def funding(assets, obligation):
    return obligation - assets, Fraction(assets, obligation)

before, after = funding(90, 100), funding(93, 106)
assert after[0] - before[0] == 3
assert after[1] < before[1]
print(f"Deficit {after[0]}m; funded {float(100 * after[1]):.2f}%")
