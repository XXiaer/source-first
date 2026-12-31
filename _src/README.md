# 官网构建

本目录维护 [source-first 官网](https://xxiaer.github.io/source-first/)。根目录是 GitHub Pages 直接发布的静态文件。React 在构建时输出 HTML，浏览器加载本地脚本后启用交互。无须在服务器端运行 Node。

## 开发

在本目录使用 Node.js 22+、npm 和 curl。先安装锁定的依赖，再构建。第一次构建会从 React Bits 拉取 Magnet，通过固定摘要校验后放入忽略目录 `.cache`。若上游实现改变，检查依赖、许可及交互后再更新摘要。浏览器运行时不需要访问组件仓库。

```sh
npm ci
npm run build
cd ..
python -m http.server 8080 --bind 127.0.0.1
```

- `app.jsx` 维护页面、示例、实测数字与跳转地址。版本变化时同步 [独立复现](https://github.com/XXiaer/source-first/blob/main/docs/replication.md)、[成对任务和模型补测](https://github.com/XXiaer/source-first/blob/main/docs/paired-delivery.md)和下载链接。将主分支 docs/experiment-view.html 原样复制为站点根目录 comparison.html。
- `folio.js` 逐帧投影 46 张曲面纸页。沿宽度积分切线，封面印刷与纸面共用坐标。`motion.js` 编排滚动、入场和退场，`../style.css` 管理布局与微交互。
- `layout.html` 和 `server.jsx` 生成首页。提交时包含构建后的 `index.html`、`assets/app.js` 和字体、图像、许可。不要提交依赖目录和临时截图。
- 字体使用本地 Public Sans 和 Noto Serif SC 子集。修改标题时检查新增字符和回退字体。字体及组件许可见 `../assets` 中的 OFL 文件、react-bits-LICENSE.txt 和 notices.txt。

## 动效时序

| 对象 | 触发 | 节奏 | 作用 |
|---|---|---|---|
| 标题 | 进入首屏 | 0 ms 起，每字相差 75 ms，持续 940 ms | 建立阅读起点 |
| 纸页 | 与标题同时 | 1.65 秒收拢，点击后约 1.42 秒完成一次翻动 | 让文字与材料对应 |
| 说明与操作 | 270 ms 起 | 每组相差 90 ms | 标题落位后接续 |
| 引用标记 | 380 ms 起 | 640 ms | 跟随末字 |
| 场景与图表 | 进入视区 | 逐字 57 ms，数字 740 ms，条形 1.1 秒 | 按组阅读 |
| 任务回放 | 访客主动播放 | 每条停留 2.3 秒 | 选中记录与答案同步 |

滚动保持原生行为。核验说明、坐标标签和操作热区保持稳定，防止读到一半被带走。顶部波形开关暂停整页动效，默认尊重系统减少动态效果设置。离屏纸页停止重绘。

复测时在翻页达到峰值时再次点击，检查能否平顺收回。用触控与键盘切换 K17，核对答案和选中记录一致。检查全部五级核验和三个数据筛选，切换动效后核对最终计数。分别试用 320px 窄屏、桌面、减少动态效果和禁用 JS 的下载路径。
