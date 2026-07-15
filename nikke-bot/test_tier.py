from services.tier import calculate_tier


tests = [
    ("优越代码伤害增加", 26.36),
    ("暴击伤害增加", 20.36),
    ("最大装弹数增加", 60.71),
    ("攻击力增加", 11.11),
    ("蓄力速度增加", 6.09)
]


for name, value in tests:

    tier = calculate_tier(
        name,
        value
    )

    print(
        name,
        value,
        "=>",
        tier,
        "阶"
    )