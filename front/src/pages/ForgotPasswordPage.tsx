import { useState } from "react";
import { Link } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { LuMail } from "react-icons/lu";
import AuthCard from "../components/login-register/AuthCard";
import InputField from "../components/login-register/InputField";
import { requestPasswordReset } from "../service/auth.service";

const schema = z.object({
  email: z
    .string()
    .min(1, "Email is required")
    .email("Email format is incorrect"),
});

type FormValues = z.infer<typeof schema>;

export default function ForgotPasswordPage() {
  const [serverError, setServerError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { email: "" },
  });

  const onSubmit = async (data: FormValues) => {
    setIsLoading(true);
    setServerError(null);
    try {
      await requestPasswordReset({ email: data.email.trim().toLowerCase() });
      setSent(true);
    } catch (err) {
      setServerError(
        err instanceof Error ? err.message : "Could not send reset email.",
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthCard
      title="Forgot password"
      subtitle="We'll send you a reset link"
      panelProps={{
        icon: <LuMail className="w-7 h-7 text-white" />,
        title: (
          <>
            Reset your
            <br />
            password
          </>
        ),
        subtitle:
          "Enter your email and we'll send a password reset link if an account exists.",
        features: [
          "Secure one-time link",
          "Works on any device",
          "Back to sign in anytime",
        ],
      }}
    >
      {sent ? (
        <div className="flex flex-col gap-4">
          <div className="bg-green-50 border border-green-200 text-green-800 text-sm rounded-xl px-4 py-3">
            If an account exists for that email, a reset link has been sent.
          </div>
          <Link
            to="/login"
            className="text-sm text-red-700 font-semibold hover:text-red-900 text-center"
          >
            Back to sign in
          </Link>
        </div>
      ) : (
        <form
          onSubmit={handleSubmit(onSubmit)}
          noValidate
          className="flex flex-col gap-3.5"
        >
          {serverError && (
            <div
              role="alert"
              className="bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl px-4 py-3"
            >
              {serverError}
            </div>
          )}
          <InputField
            id="email"
            label="Email"
            type="email"
            placeholder="you@example.com"
            autoComplete="email"
            error={errors.email?.message}
            icon={<LuMail />}
            {...register("email")}
          />
          <button
            type="submit"
            disabled={isLoading}
            className="w-full h-10 rounded-xl text-sm font-semibold text-white bg-red-700 hover:bg-red-800 transition-all disabled:opacity-60 disabled:cursor-not-allowed flex items-center justify-center gap-2"
          >
            {isLoading ? (
              <>
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                Sending...
              </>
            ) : (
              "Send reset link"
            )}
          </button>
          <p className="text-center text-xs text-neutral-400">
            Remembered it?{" "}
            <Link
              to="/login"
              className="text-red-700 font-semibold hover:text-red-900"
            >
              Sign in
            </Link>
          </p>
        </form>
      )}
    </AuthCard>
  );
}
