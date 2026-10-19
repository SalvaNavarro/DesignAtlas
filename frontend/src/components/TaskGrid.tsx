import { TaskCard } from './TaskCard'
import type { TaskCard as TaskCardData } from '../types/task'

interface TaskGridProps {
  tasks: TaskCardData[]
  resultLabels?: ReadonlyMap<string, string>
}

export function TaskGrid({ tasks, resultLabels }: TaskGridProps) {
  return (
    <div className="task-grid">
      {tasks.map((task) => (
        <TaskCard key={`${task.projectId}-${task.taskNo}`} task={task} resultLabel={resultLabels?.get(`${task.projectId}:${task.taskNo}`)} />
      ))}
    </div>
  )
}
