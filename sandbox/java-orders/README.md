# 订单优惠隔离样例

金额单位为分。订单满 20000 分减 2000 分，每单一次。优惠券与满减取较大值。优惠后满 10000 分免邮，否则收取 800 分运费。小计和券额非负，券额不得超过小计。

使用 JDK 21 编译至 Java 17，Maven 3.9.16、JUnit Jupiter 5.12.2 和 Surefire 3.5.6。依赖已缓存时可在项目根目录运行以下命令。

    mvn -o -B -ntp -Dtest=lab.CheckoutTest test

本目录仅用于测试 Agent Router。不要共享 target 下的原始 Surefire 报告，其中可能包含本机环境信息。
