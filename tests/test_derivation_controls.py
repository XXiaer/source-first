"""Deterministic developer controls. Never count these as unseen model responses."""
from unittest import TestCase

if __package__:
    from .test_transfer import ok
else:
    from test_transfer import ok


def controls():
    for i in range(1, 13):
        count, price, fee = 2 + i, 9 + i, 1 + i
        due = count * price + fee
        yield (f"购买{count}本画册，每本{price}元，另付运费{fee}元。",
               f"应付{due}元。", f"应付{due-fee}元。")
        yield (f"Subtotal EUR {price * count} minus EUR {fee}.",
               f"Total EUR {price*count-fee}.", f"Total EUR {due}.")
        yield (f"把{count * i * 10}厘米布料等分成{count}段。",
               f"每段{i*10}厘米。", f"每段{i*10+1}厘米。")
        yield (f"{count * (20+i)} milliliters divided equally among {count} cups.",
               f"每杯{20+i}毫升。", f"每杯{count*(20+i)}毫升。")
        yield (f"活动当日09:{i:02d}开始，10:20结束，期间只休息{fee}分钟。",
               f"活动实际用时{80-i-fee}分钟。", f"活动实际用时{80-i}分钟。")
        yield (f"周一有{20+i}人，周二有{20+count}人，两天都来的有{fee}人。",
               f"去重后{40+i+count-fee}人。", f"去重后{40+i+count}人。")
        yield (f"Of {i*20} survey respondents, {i*3} chose green.",
               "受访者中15%选择绿色。", "受访者中15%选择红色。")
        yield (f"全校共{i*100}名学生，抽取{i*20}名学生，问卷全部收回。其中{i*3}人赞同。",
               "受访者中15%赞同。", "全校15%赞同。")
        yield (f"Order A{i} was delivered. Order B{i} is in transit.",
               f"A{i} 已送达。", f"B{i} 已送达。")
        yield (f"Version {i}.2 supports export. Version {i}.1 does not support export.",
               f"{i}.2 版支持导出。", f"{i}.1 版支持导出。")


class NumericControls(TestCase):
    def test_mutations(self):
        for source, good, bad in controls():
            with self.subTest(material=source):
                self.assertTrue(ok(source, good), good)
                self.assertFalse(ok(source, bad), bad)
