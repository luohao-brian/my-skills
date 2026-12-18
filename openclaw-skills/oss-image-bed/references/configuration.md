# 安装与排查

## 检查命令

在 agent 实际使用的终端执行 `command -v oss-image-bed` 和 `oss-image-bed upload --help`。读取技能目录只会加载说明。命令由 PATH 发现，存储 SDK 和配置由命令加载。遇到依赖错误，请检查命令绑定的虚拟环境，避免切换到系统 Python。

## 安装命令

以下操作供部署者使用。已有包含 `requests` 和所选厂商 SDK 的虚拟环境时，直接将 `venv` 设为该环境的绝对路径，跳过创建和安装依赖两步。

```bash
venv="$HOME/.local/share/oss-image-bed/venv"
uv venv --python 3.12 "$venv"
uv pip install --python "$venv/bin/python" -r "{baseDir}/requirements.txt"
bash "{baseDir}/scripts/install-command.sh" "$venv" "$HOME/.local/bin"
```

第二个参数是已加入 agent PATH 的命令目录。安装时会记录当前技能和虚拟环境的绝对路径。移动任一目录后重新安装命令。第三个参数决定凭据来源。

- 省略时，命令使用进程已有的环境变量。
- 传入 `--login` 时，缺少必填变量才会启动 Bash 登录环境，适合通过登录配置导出凭据的本机。
- 传入受信任的 Bash 环境文件绝对路径时，命令每次在子进程中加载该文件，只导入下表中非空的变量。文件须由管理员维护，限制访问权限，并放在技能目录之外。

## 存储配置

上传端需要以下变量。使用已存在、私有访问、标准存储且从未开启版本控制的桶。隔离环境若由宿主机代为上传，只需让 agent 使用部署好的命令，凭据保留在上传端。

| 变量 | 值 |
| --- | --- |
| `IMAGE_BED_PROVIDER` | `tos` / `volcengine`，或 `oss` / `aliyun` / `ali` |
| `IMAGE_BED_ACCESS_KEY` | 所选厂商的 AccessKey ID |
| `IMAGE_BED_SECRET_KEY` | 所选厂商的 AccessKey Secret |
| `IMAGE_BED_BUCKET` | 桶名，不含域名或路径 |
| `IMAGE_BED_REGION` | 桶地域，例如 `cn-beijing` |
| `IMAGE_BED_ENDPOINT` | 可选，默认从地域推导官方 HTTPS 外网 endpoint；必须为所选厂商官方对象存储域名 |
| `IMAGE_BED_CUSTOM_DOMAIN` | 可选，已绑定同一桶的 HTTPS 域名；只用于生成访问 URL，不更改 API endpoint |

可以在已有火山环境中引用当前凭据，并指定实际桶名和地域。

```bash
export IMAGE_BED_PROVIDER=tos
export IMAGE_BED_ACCESS_KEY="$VOLCENGINE_ACCESS_KEY"
export IMAGE_BED_SECRET_KEY="$VOLCENGINE_SECRET_KEY"
export IMAGE_BED_REGION="$VOLCENGINE_DEFAULT_REGION"
export IMAGE_BED_BUCKET=your-private-bucket
```

`VOLCENGINE_ENDPOINT` 可能是控制面域名。默认让命令根据地域计算 TOS 数据面地址。

## 自动清理

桶管理员可在首次部署时运行 `oss-image-bed setup-lifecycle`。桶没有生命周期规则时，命令创建仅匹配 `image_bed_temp/` 的 1 天过期规则。已有兼容规则时只验证。已有其他规则但缺少兼容规则时停止，交由桶管理员通过官方 API 合并。部署期间应避免其他进程同时更新桶生命周期。

并发 agent 只运行 `upload`，不运行 setup。上传读取规则，不写桶配置、不使用共享临时文件。规则必须无标签/大小过滤、无转储行为，且精确匹配专用前缀、1 天过期。版本控制必须从未开启，避免删除后保留历史版本。

最小运行权限：上传对象、读取生命周期、读取桶版本状态；部署另需设置生命周期。TOS 使用对应 TOS IAM action，OSS 使用 `oss:PutObject`、`oss:GetBucketLifecycle`、`oss:GetBucketVersioning`，部署另需 `oss:PutBucketLifecycle`。签名凭证还需读取目标对象的权限。

上传使用私有对象 ACL、标准存储、正确的 Content-Type、`Content-Disposition: inline` 和 `Cache-Control: private, no-store`。脚本在上传后检查无签名 URL 不能匿名访问，防止桶策略绕过链接有效期；已下载的副本无法撤回。临时 STS 凭证不在当前配置合同内，使用 AK/SK。

## 输出与失败

成功 JSON：`ok`、`provider`、`bucket`、`object_key`、`url`、`expires_in`（秒）、`expires_at`（UTC）、`size_bytes`、`content_type`、`cleanup`。

`cleanup` 说明 `expiration_days: 1`、`deletion: asynchronous`。不要用它计算精确删除时刻。返回 URL 含临时访问签名，仅向需要使用该文件的调用方交付。

失败 JSON 只包含安全错误类别/代码，配置错误附可操作说明；不输出 SDK 原始异常、HTTP 请求或凭证。网络失败后不要盲目重传大文件；上传后的失败可能已留下待自动清理的对象。

## 官方资料

- [OSS 生命周期 API](https://help.aliyun.com/zh/oss/developer-reference/putbucketlifecycle)
- [OSS 签名 URL](https://help.aliyun.com/zh/oss/developer-reference/sign)
- [OSS 自定义域名与预览](https://help.aliyun.com/zh/oss/user-guide/access-buckets-via-custom-domain-names)
- [TOS 生命周期 API](https://www.volcengine.com/docs/6349/196022)
- [TOS Python SDK](https://github.com/volcengine/ve-tos-python-sdk)
