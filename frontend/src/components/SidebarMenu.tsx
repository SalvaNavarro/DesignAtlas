import { handleInternalNavigation } from '../navigation'
import './SidebarMenu.css'

interface SidebarMenuProps {
  id: string
  open: boolean
  onClose: () => void
}

const menuItems = [
  { href: '/loader', label: 'Content loader' },
]

export function SidebarMenu({ id, open, onClose }: SidebarMenuProps) {
  const currentPath = window.location.pathname

  return (
    <>
      <SidebarOverlay open={open} onClick={onClose} />
      <aside
        id={id}
        className={'sidebar-menu' + (open ? ' sidebar-menu--open' : '')}
        aria-hidden={!open}
      >
        <nav className='sidebar-menu__nav' aria-label='Menu navigation'>
          {open ? menuItems.map((item) => (
            <a
              className={'sidebar-menu__link' + (currentPath === item.href ? ' sidebar-menu__link--active' : '')}
              href={item.href}
              key={item.href}
              onClick={(event) => {
                handleInternalNavigation(item.href)(event)
                onClose()
              }}
              tabIndex={open ? undefined : -1}
              aria-current={currentPath === item.href ? 'page' : undefined}
            >
              {item.label}
            </a>
          )) : null}
        </nav>
      </aside>
    </>
  )
}

function SidebarOverlay({ open, onClick }: { open: boolean; onClick: () => void }) {
  return (
    <button
      type='button'
      className={'sidebar-overlay' + (open ? ' sidebar-overlay--open' : '')}
      aria-label='Close menu'
      onClick={onClick}
      tabIndex={open ? undefined : -1}
    />
  )
}
