interface HamburgerButtonProps {
  controls: string
  open: boolean
  onClick: () => void
}

export function HamburgerButton({ controls, open, onClick }: HamburgerButtonProps) {
  return (
    <button
      type='button'
      className={'header__hamburger-button' + (open ? ' header__hamburger-button--open' : '')}
      aria-label={open ? 'Close menu' : 'Open menu'}
      aria-controls={controls}
      aria-expanded={open}
      onClick={onClick}
    >
      <span className='header__hamburger-line' />
      <span className='header__hamburger-line' />
      <span className='header__hamburger-line' />
    </button>
  )
}
