import { defineStore } from 'pinia'

/**
 * 输入草稿 —— 存在 localStorage 里。
 *
 * 为什么存本地而不是内存：评分要跑几十秒，中间可能刷新页面或切走再回来。
 * 丢了 JD 原文要重新粘一遍，很烦。
 */
export const useDraftStore = defineStore('draft', {
  state: () => ({
    jobContent: localStorage.getItem('draft_job') || '',
    resumeContent: localStorage.getItem('draft_resume') || ''
  }),

  actions: {
    setJobContent(content: string) {
      this.jobContent = content
      localStorage.setItem('draft_job', content)
    },

    setResumeContent(content: string) {
      this.resumeContent = content
      localStorage.setItem('draft_resume', content)
    },

    clearJobDraft() {
      this.jobContent = ''
      localStorage.removeItem('draft_job')
    },

    clearResumeDraft() {
      this.resumeContent = ''
      localStorage.removeItem('draft_resume')
    },

    clearAll() {
      this.clearJobDraft()
      this.clearResumeDraft()
    }
  }
})
