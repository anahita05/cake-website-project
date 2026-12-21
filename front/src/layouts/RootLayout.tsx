import { Outlet } from "react-router-dom";
import Navbar from "../components/layout/Navbar";
import AuthBootstrap from "../components/auth/AuthBootstrap";

export default function RootLayout() {
  return (
    <>
      <AuthBootstrap />
      <Navbar />
      <Outlet />
    </>
  );
}