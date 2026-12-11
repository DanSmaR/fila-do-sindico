import { useState, type SubmitEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { useRedirecionarLogado } from '../auth/useRedirecionarLogado'
import { MarcaCaixa } from '../components/MarcaCaixa'
import { LIMITE_EMAIL, LIMITE_SENHA } from '../lib/validacao'

export function Login() {
  const { signIn } = useAuth()
  const destinoLogado = useRedirecionarLogado()
  const { state } = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  if (destinoLogado) {
    const search = destinoLogado === '/quadro' && typeof state?.search === 'string'
      ? state.search
      : ''
    return <Navigate to={{ pathname: destinoLogado, search }} replace />
  }

  async function handleSubmit(e: SubmitEvent<HTMLFormElement>) {
    e.preventDefault()
    setSubmitting(true)
    setError(await signIn(email, password))
    setSubmitting(false)
  }

  return (
    <main className="tela-centralizada">
      <div className="caixa">
        <MarcaCaixa />
        <form className="formulario" onSubmit={handleSubmit}>
          <label className="campo">
            <span className="campo-rotulo">E-mail</span>
            <input
              type="email"
              required
              maxLength={LIMITE_EMAIL}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className="campo">
            <span className="campo-rotulo">Senha</span>
            <input
              type="password"
              required
              maxLength={LIMITE_SENHA}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && (
            <p role="alert" className="aviso aviso-erro">
              {error}
            </p>
          )}
          <button
            type="submit"
            className="botao botao-principal botao-largo"
            disabled={submitting}
          >
            {submitting ? 'Entrando…' : 'Entrar'}
          </button>
        </form>
        <nav className="caixa-links" aria-label="Criar conta">
          <Link to="/cadastro-gestor">Criar conta de gestor</Link>
          <Link to="/cadastro">Criar conta de morador</Link>
        </nav>
      </div>
    </main>
  )
}
