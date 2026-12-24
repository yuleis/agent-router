# 字符串脱敏

使用 Python 3.11 及以上版本，仅依赖标准库。在项目根目录导入。

~~~python
from sandbox.masking import mask_phone, mask_email, mask_text

mask_phone("+8613812345678")  # +86138****5678
mask_email("x@example.com")  # ***@example.com
mask_text("邮箱alice@example.com，电话13812345678")
# 邮箱a***@example.com，电话138****5678
~~~

前两个函数要求整个字符串匹配。mask_text 扫描任意文本，优先处理完整邮箱并保留域名。无匹配时返回原文，非字符串输入抛出 TypeError。

- 手机号为 1 开头、第二位为 3 至 9 的连续 11 位半角数字，可带紧邻的 +86。保留前 3 后 4 位，中间固定为四个星号。跳过更长数字串。
- 常见 ASCII 邮箱用户名支持字母、数字、下划线、百分号、加减号和分隔各段的点。保留首字符并追加三个星号，单字符用户名仅输出三个星号。域名末段至少有两个英文字母。

仅用于功能验证。带分隔符的号码、国际化邮箱和带引号的用户名不在支持范围内。文本扫描可能漏匹配或误匹配。

在项目根目录运行测试

~~~sh
python -B -m unittest sandbox.masking.test_masker -v
~~~
