# cust-campus-net

长春理工大学校园网认证与一卡通相关客户端：uni-app 手机端、网页版、命令行自动登录、MAC 切换工具。

| 项目 | 说明 | 版本 | 分支 |
|---|---|---|---|
| [校园网登录 · uni-app 手机端](projects/campus-login-app) | uni-app 编写的校园网认证客户端，支持账号保存、一键登录、状态查询 | `v2.0` | `campus-login-app/v1.1`、`campus-login-app/v1.0` |
| [校园网登录 · 网页版](projects/campus-login-web) | 纯前端网页实现，浏览器直接完成认证，无需安装 | `web` | — |
| [校园网自动登录 · 批处理版](projects/campus-net-autologin) | Windows 批处理 + Python 的自动登录器，含开机自启、状态面板、接口调试台、旧位置清理 | `v1` | — |
| [校园网自动登录 · MAC 切换增强版](projects/cust-campus-net-login) | 在批处理版基础上增加一键换 MAC、恢复原 MAC、连通性自检 | `v2` | — |
| [校园一卡通工具](projects/custcard) | 一卡通余额与消费查询客户端，PyQt 界面 + 会话保持 + 图标生成 | `v1` | — |

文本文件 86 个，图片 13 张。

> 密钥、Cookie 与会话令牌在入库前已剔除或替换为 `<REDACTED>`。
