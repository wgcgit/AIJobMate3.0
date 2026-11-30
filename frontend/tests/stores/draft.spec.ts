import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useDraftStore } from '@/stores/draft'

describe('useDraftStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  it('应该保存 JD 草稿', () => {
    const store = useDraftStore()
    store.setJobContent('Java 后端岗位描述')

    expect(store.jobContent).toBe('Java 后端岗位描述')
    expect(localStorage.setItem).toHaveBeenCalledWith('draft_job', 'Java 后端岗位描述')
  })

  it('应该保存简历草稿', () => {
    const store = useDraftStore()
    store.setResumeContent('我的简历内容')

    expect(store.resumeContent).toBe('我的简历内容')
    expect(localStorage.setItem).toHaveBeenCalledWith('draft_resume', '我的简历内容')
  })

  it('清空 JD 草稿不应动简历草稿', () => {
    const store = useDraftStore()
    store.setJobContent('JD')
    store.setResumeContent('简历')

    store.clearJobDraft()

    expect(store.jobContent).toBe('')
    expect(store.resumeContent).toBe('简历')
  })

  it('清空简历草稿不应动 JD 草稿', () => {
    const store = useDraftStore()
    store.setJobContent('JD')
    store.setResumeContent('简历')

    store.clearResumeDraft()

    expect(store.resumeContent).toBe('')
    expect(store.jobContent).toBe('JD')
  })

  it('clearAll 应该清掉两个草稿', () => {
    const store = useDraftStore()
    store.setJobContent('JD')
    store.setResumeContent('简历')

    store.clearAll()

    expect(store.jobContent).toBe('')
    expect(store.resumeContent).toBe('')
    expect(localStorage.removeItem).toHaveBeenCalledWith('draft_job')
    expect(localStorage.removeItem).toHaveBeenCalledWith('draft_resume')
  })
})
