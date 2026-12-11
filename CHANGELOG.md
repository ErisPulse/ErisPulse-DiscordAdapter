# 更新日志

所有版本更新遵循 [语义化版本控制](https://semver.org/lang/zh-CN/) 规范。

> **如何阅读本日志**
> 每个版本分为 "新增"/"变更"/"修复"/"移除"/"废弃" 等部分。建议开发者在升级前先阅读对应版本的 Breaking Change 和修复内容。

> **贡献日志**
> 如需为新版本添加日志，请在对应版本号下补充内容，并注明日期和主要贡献者。

---

## 规则

### 必须包含的信息
1. **贡献者信息**：每项变更必须标明贡献者，格式为 `@Github用户名`
2. **变更类型**：明确标识变更类型（新增/变更/修复/移除/废弃等）
3. **日期信息**：版本发布日期采用 `YYYY/MM/DD` 格式

### 示例格式

```markdown
## [version] - 2025/08/20
> 开发版本

### 新增

- By [贡献者](https://github.com/贡献者)
  - `模块名` 模块新增功能描述：
    - 具体功能点1
    - 具体功能点2
```

---

## [4.4.6] - 2026/12/11

### 修复

- 协议健壮性：REST 与附件上传遇 HTTP 429 按 `retry_after`/`Retry-After` 退避重试（最多 3 次、单次等待封顶 60s），请求真正使用 `default_timeout`；Gateway HELLO 等待与事件接收显式超时（10s/90s 空闲判定半开），重连改为指数退避+抖动（5s 起、60s 封顶，连续 8 次失败后冷却 300s 再试探），重连前显式关闭旧连接。

## [4.4.5] - 2026/12/11

### 变更

- `call_api` 对 `upload_file` / `get_file` 及分片传输动作返回 `retcode=10002`（Discord REST 无对应资源登记与分片接口，此前会打到平台端点得到误导性 404）；Discord REST 真实失败仍透传 `34100`。

## [4.4.4] - 2026/12/09

### 修复

- `Api.get_user_info` 补齐 OneBot12 必需字段 `user_remark`；Discord 不提供备注，固定返回空字符串。

## [4.1.0] - 2026/07/08

### 变更

- 配置字段 metadata 迁移至新格式：`description` 支持 i18n（`{"i18n": ..., "default": ...}`），`webui` 键更名 `ui`
- `token` 字段新增 `ui.placeholder` 占位提示（支持 i18n）
- 新增 `_schema_meta.group_labels` 分组显示名（`basic` / `advanced`，Dashboard 分区标题）
- 启动时通过 `register_config_i18n` 注册中英文翻译
- **全面国际化**：所有日志/错误消息通过 `i18n.t()` 输出，注册 zh-CN/en 双语翻译
  - 配置加载、Gateway 连接、IDENTIFY/RESUME、心跳、事件监听、REST API、关闭流程等全部覆盖
