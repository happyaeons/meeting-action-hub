#!/bin/zsh -f
set -eu
cd "${0:A:h}"

if [[ ! -t 0 ]]; then
  print '请在访达中双击本文件，在本机终端里输入密钥。'
  exit 1
fi

# run.command reuses an existing service, which would miss the new credentials.
HUB_PORT=''
for port in {8767..8786}; do
  if ! /usr/sbin/lsof -nP -t -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    HUB_PORT=$port
    break
  fi
done
if [[ -z "$HUB_PORT" ]]; then
  print '没有可用端口，请先在之前的 GPT 启动窗口按 Control + C。'
  exit 1
fi
export HUB_PORT

print '会后行动台 · GPT 文字分析'
print '密钥只供本次运行使用。录音在本机转写。'
print '选择 DeepAgents 模型生成时，会将标题、日期和发言发送给所选服务，可能产生费用。'
print
read -r 'provider?选择接口　1 OpenAI 官方（默认）　2 其他兼容服务　'
case "$provider" in
  1|'')
    OPENAI_BASE_URL='https://api.openai.com/v1'
    LLM_MODEL='gpt-5.4-mini'
    print "接口　$OPENAI_BASE_URL　　默认模型　$LLM_MODEL"
    ;;
  2)
    read -r 'OPENAI_BASE_URL?输入服务商提供的 HTTPS Base URL（一般以 /v1 结尾）　'
    if [[ "$OPENAI_BASE_URL" != https://?* || "$OPENAI_BASE_URL" == *[[:space:]@?#]* ]]; then
      print '地址无效。请填写服务商给出的 HTTPS 接口根地址，地址中不要包含密钥。'
      exit 1
    fi
    read -r 'models?输入服务商支持的模型 ID，多个用英文逗号分隔，首项为默认模型　'
    if [[ ! "$models" =~ '^[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127}(,[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127})*$' || "$models" == *://* ]]; then
      print '请填写有效的模型 ID，用英文逗号分隔，不加空格。'
      exit 1
    fi
    LLM_MODEL="${models%%,*}"
    if [[ "$models" == *,* ]]; then export LLM_MODELS="$models"; fi
    print '请只使用该服务商签发的密钥。'
    ;;
  *)
    print '请重新打开并选择 1 或 2。'
    exit 1
    ;;
esac

print '本次运行可在页面选择模型，具体可用性取决于账号权限。'
read -rs 'OPENAI_API_KEY?在此粘贴 API Key（不显示字符），然后按回车　'
print
if [[ -z "$OPENAI_API_KEY" || "$OPENAI_API_KEY" == *[[:space:]]* ]]; then
  print '未输入密钥或密钥包含空白，已取消启动。'
  exit 1
fi
export OPENAI_BASE_URL LLM_MODEL OPENAI_API_KEY
print '请在新页面选择「新建会议 → 分析方式 → DeepAgents 模型 → 分析模型」。'
print '也可在已保存的会议详情中换模型。确认重新提取后会保存新版。'
print '保持本窗口开启。按 Control + C 可结束本次服务。'
exec ./run.command
