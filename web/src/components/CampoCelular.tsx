import { useId } from 'react'
import { formatarCelular } from '../lib/celular'

type Props = {
  valor: string
  erro: string | null
  onChange: (valor: string) => void
  onVazio: () => void
}

export function CampoCelular({ valor, erro, onChange, onVazio }: Props) {
  const erroId = useId()

  return (
    <label className="campo">
      <span className="campo-rotulo">
        Celular (WhatsApp) <span className="obrigatorio">*</span>
      </span>
      <input
        required
        type="tel"
        autoComplete="tel"
        placeholder="(11) 99999-8888"
        value={valor}
        aria-invalid={erro ? true : undefined}
        aria-describedby={erro ? erroId : undefined}
        onChange={(e) => onChange(formatarCelular(e.target.value))}
        onInvalid={(e) => {
          e.preventDefault()
          onVazio()
        }}
      />
      {erro && (
        <span id={erroId} role="alert" className="campo-erro">
          {erro}
        </span>
      )}
    </label>
  )
}
