import random


def main():
    """猜数字小游戏"""
    print("=" * 40)
    print("  猜数字小游戏")
    print("=" * 40)
    print("规则：系统随机生成一个 1~100 之间的整数，你来猜！")
    print("每猜一次会提示「大了」或「小了」，直到猜中为止。")
    print("输入 0 可随时退出游戏。\n")

    # 生成 1~100 的随机整数
    target = random.randint(1, 100)
    attempts = 0  # 记录猜测次数

    while True:
        try:
            guess = int(input("请输入你猜的数字（1~100）："))
        except ValueError:
            print("请输入一个有效的整数！\n")
            continue

        if guess == 0:
            print(f"你选择退出游戏，答案是 {target}，下次加油！")
            break

        # 校验输入范围
        if guess < 1 or guess > 100:
            print("请输入 1~100 之间的数字！\n")
            continue

        attempts += 1

        # 判断猜测结果
        if guess < target:
            print("小了，再试试！\n")
        elif guess > target:
            print("大了，再试试！\n")
        else:
            print(f"恭喜你猜对了！答案就是 {target}，你一共猜了 {attempts} 次。")
            break


if __name__ == "__main__":
    main()
