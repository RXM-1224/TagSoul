import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout.tsx'
import Home from './pages/Home.tsx'
import Catalog from './pages/Catalog.tsx'
import ProductDetail from './pages/ProductDetail.tsx'
import Artist from './pages/Artist.tsx'
import Advisor from './pages/Advisor.tsx'
import Checkout from './pages/Checkout.tsx'
import Staff from './pages/Staff.tsx'
import { Container } from './components/ui.tsx'

function NotFound() {
  return (
    <Container>
      <div className="py-24 text-center">
        <p className="font-serif text-[22px]">这一页不在了</p>
        <p className="mt-3 text-[12px] text-muted">可能链接有误，回作品里看看。</p>
      </div>
    </Container>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="catalog" element={<Catalog />} />
          <Route path="product/:id" element={<ProductDetail />} />
          <Route path="artist/:id" element={<Artist />} />
          <Route path="advisor" element={<Advisor />} />
          <Route path="checkout" element={<Checkout />} />
          <Route path="staff" element={<Staff />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
