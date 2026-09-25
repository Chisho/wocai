import { useCallback, useEffect, useState } from 'react'

import { api } from '../api/client'
import type { ProjectListView } from '../api/types'

/**
 * The pre-project screen: every project the store knows, a create form, and
 * per-row rename and delete. Selecting a row (or creating one) calls `onOpen`
 * with the project id; `App` keeps that id in React state only.
 */
export function ProjectPicker({ onOpen }: { onOpen: (id: string) => void }) {
  const [projects, setProjects] = useState<ProjectListView['projects']>([])
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      const listing = await api.listProjects()
      setProjects(listing.projects)
    } catch (failure) {
      setError((failure as Error).message)
    }
  }, [])
  useEffect(() => {
    void refresh()
  }, [refresh])

  const create = async () => {
    try {
      const { id } = await api.createProject(name.trim())
      setName('')
      await refresh()
      onOpen(id)
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const remove = async (id: string) => {
    if (!window.confirm(`Delete project "${id}" and its entire folder? This cannot be undone.`)) return
    try {
      await api.deleteProject(id)
      await refresh()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const rename = async (id: string) => {
    const next = window.prompt(`Rename "${id}" to:`, id)
    if (!next || next.trim() === id) return
    try {
      await api.renameProject(id, next.trim())
      await refresh()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  return (
    <div className="picker">
      <h1>Wocai</h1>
      {error && <p className="error">{error}</p>}
      <form
        className="picker-new"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) void create()
        }}
      >
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New project name" />
        <button type="submit" data-testid="project-create" disabled={!name.trim()}>
          Create
        </button>
      </form>
      <ul>
        {projects.map((project) => (
          <li key={project.id}>
            <button className="link" onClick={() => onOpen(project.id)}>
              {project.id}
            </button>
            <button onClick={() => rename(project.id)}>Rename</button>
            <button onClick={() => remove(project.id)}>Delete</button>
          </li>
        ))}
      </ul>
    </div>
  )
}
