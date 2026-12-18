# 发行说明

**AER-NC 4.0 分层科学数组无损归档二进制规范**  
AER-NC 4.0 — Lossless Scientific Array Archives, Binary Format Specification  
2026-12-17 · 文件修订 4 · 参考实现 5.0.1

作者为陈钧湃（Junpai Chen）。本版沿用 AER-NC 4.0.0 的项目结构，以 5.0.0 第二轮源码为实现基础。版权与 MIT 许可见 [LICENSE](LICENSE)，第三方依赖与 PDF 字体说明见 [THIRDPARTY.md](THIRDPARTY.md)。发行件包含合成测试向量、样本标识、摘要与测量记录。ERA5、WRF 和 GOES 研究原件及其归档由数据持有人单独保管。

## 规范与引用

[中文 Markdown](docs/AER-NC-4.0-CN.md) 为规范正文，[英文版](docs/AER-NC-4.0-EN.md) 用于互操作，PDF 供阅读。`4.0` 表示文件格式。`5.0.1` 表示生成与读取归档的软件。改变既有码流的解释需要引入新的文件修订号。

建议引用格式为 Junpai Chen. *AER-NC 5.0.1. Lossless Scientific Array Archives.* Wire revision 4, 2026-12-17. 机器可读信息见 [CITATION.cff](CITATION.cff)。引用实验数据时另列测量版本、输入 SHA-256、变量范围、编码策略、块尺寸、引用策略、校验方式、硬件及线程设置。5.0.0 性能记录应标注实际实验版本。

本规范由项目维护。未声明 DOI、注册 MIME 类型、外部认证或同行评审。设计参考资料见附录 A。与其他项目的技术联系不代表背书或码流兼容。

## 文件核验

[发行说明](RELEASE.md) 区分完整项目包、纯源码和验证附件。包内清单覆盖除清单自身之外的文件。请从可信独立渠道取得外部摘要，校验下载包后再运行代码。内部校验用于检测意外变化，无法证明作者身份。

如发现互操作差异，请提供规范节号、最小样本、编码十六进制、预期还原字节、实现版本与平台。发布前删除私有路径和数据。
