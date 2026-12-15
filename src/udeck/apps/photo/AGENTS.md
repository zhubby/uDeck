# photo/
> L2 | Parent: ../AGENTS.md

__init__.py: 只读照片应用的包入口。
files.py: 校验本地来源与文件版本，按相对路径自然排序。
library.py: 按批发布有变化的照片，来源扫描成功后替换索引。
decode.py: 按格式、方向和内存预算读取首帧。
cache.py: 限制像素内存与磁盘占用，优先释放预取图。
images.py: 调度视口内与相邻图像，按版本发布并撤销已淘汰的缩略图地址。
controller.py: 分派按键，协调来源焦点、临时浏览与查看位置。
external.py: 校验 Files 请求，异步枚举同级图片并请求桌面返回。
view.py: 按视口和校正后的原图尺寸约束缩放平移。
qml/: 挂载图库、查看器与随场景切换的按键提示。

[PROTOCOL]: Update this header on change, then check AGENTS.md
