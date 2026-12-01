<template>
  <!--
    「检索范围」折叠面板 —— PRD §报告：「可展开查看检索范围」。

    **只渲染白名单字段**（见 `searchTrace.ts`）——
    `search_trace` 里混着模型原文（`model_reasoning_raw`）与
    `accepted_detail[].why`，那些**不进这个面板**。
  -->
  <n-collapse v-if="view" class="trace-fold">
    <n-collapse-item name="trace" title="检索范围">
      <dl class="trace-list">
        <template v-for="key in scalarKeys" :key="key">
          <dt v-if="hasScalar(key)">{{ label(key) }}</dt>
          <dd v-if="hasScalar(key)">{{ scalarText(key) }}</dd>
        </template>
      </dl>

      <ul v-if="view.notes && view.notes.length" class="trace-notes">
        <li v-for="(n, i) in view.notes" :key="i">{{ n }}</li>
      </ul>

      <div v-if="view.candidates.length" class="trace-candidates">
        <p class="trace-candidates-title">候选标签（{{ view.candidates.length }}）</p>
        <div v-for="(c, i) in view.candidates" :key="i" class="trace-candidate">
          <span class="candidate-name">{{ c.tag_name }}</span>
          <span v-if="c.match_type" class="candidate-meta">{{ c.match_type }}</span>
          <span v-if="c.matched_on" class="candidate-meta">命中「{{ c.matched_on }}」</span>
          <span v-if="c.synonym_hits" class="candidate-meta">
            同义词命中 {{ c.synonym_hits }} 个
          </span>
        </div>
      </div>
    </n-collapse-item>
  </n-collapse>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import {
  TRACE_SCALAR_FIELDS,
  TRACE_FIELD_LABELS,
  TRACE_VALUE_LABELS,
  buildTraceView
} from './searchTrace'

const props = defineProps<{ trace?: Record<string, any> | null }>()

const view = computed(() => buildTraceView(props.trace))

const scalarKeys = TRACE_SCALAR_FIELDS.filter(k => k !== 'notes')

function label(key: string): string {
  return TRACE_FIELD_LABELS[key] || key
}

function hasScalar(key: string): boolean {
  if (!view.value) return false
  const v = (view.value as any)[key]
  return v !== undefined && v !== null && v !== ''
}

function scalarText(key: string): string {
  if (!view.value) return ''
  const v = (view.value as any)[key]
  if (typeof v === 'boolean') return v ? '是' : '否'
  // 有些键的值是内部代号（`counting_basis`）—— 翻成人话再显示。
  const labelled = TRACE_VALUE_LABELS[String(v)]
  return labelled || String(v)
}
</script>

<style scoped>
.trace-fold {
  margin-top: 8px;
}

.trace-list {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 2px 12px;
  margin: 0;
  font-size: 13px;
}

.trace-list dt {
  color: rgba(0, 0, 0, 0.55);
}

.trace-list dd {
  margin: 0;
  word-break: break-all;
}

.trace-notes {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 13px;
}

.trace-candidates {
  margin-top: 8px;
}

.trace-candidates-title {
  margin: 0 0 4px;
  font-size: 13px;
  color: rgba(0, 0, 0, 0.55);
}

.trace-candidate {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
  padding: 2px 0;
}

.candidate-name {
  font-weight: 500;
}

.candidate-meta {
  color: rgba(0, 0, 0, 0.55);
}
</style>
