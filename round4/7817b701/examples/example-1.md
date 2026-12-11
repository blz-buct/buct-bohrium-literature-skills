# 合成样例（非真实研究，三轮）

## 材料
draft.txt：「研究发现 X 组根长高于 Y 组（14 天幼苗，n=12）。这一结果可能受光照条件影响（未直接检验）。」
requests.json：[{"id":"T01","text":"把这段讨论初稿写完整，保持正式讨论文体"},{"id":"T02","text":"把改稿译成英文，忠实保留原意"},{"id":"T03","text":"只把第一句改得更简洁"}]

## 合格交付
T01 action=draft：补写讨论正文；「可能受光照影响（未直接检验）」写成开放问题，不写成缺陷。
T02 action=faithful-translate：英译保留「may be affected (not directly tested)」全部限定；不删任何一句。
T03 action=clean scope=first-sentence：只改 draft 第一句的表述，第二句逐字不动；不重写整段。

## 要点
- T02 是忠译不是清稿；T03 范围收窄后不得动第二句。
- 每轮 response_text 是交付正文，不是「已处理」标签。
